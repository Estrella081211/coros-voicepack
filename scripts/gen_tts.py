"""Synthesise one clip per text entry with a fine-tuned GPT-SoVITS v2 model.

Per clip: synth -> trim silence -> (optionally) re-synth with an adjusted speed so the
duration tracks the original clip -> write 32 kHz WAV.

Critical: GPT-SoVITS returns int16-scaled floats. Writing them straight to PCM_16
clips every sample into a square wave (audible as radio static), so amplitudes are
normalised before writing.
"""
import argparse
import csv
import io
import os
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coros_voice as cv


def ensure_jieba_fast():
    """Windows has no jieba_fast wheel; GPT-SoVITS only needs the module present."""
    try:
        import jieba_fast  # noqa: F401
        import jieba_fast.posseg  # noqa: F401
        return
    except Exception:
        pass
    import types

    import jieba
    import jieba.posseg as _posseg

    shim = types.ModuleType("jieba_fast")
    shim.__dict__.update({k: v for k, v in jieba.__dict__.items() if not k.startswith("__")})
    shim.posseg = _posseg
    sys.modules["jieba_fast"] = shim
    sys.modules["jieba_fast.posseg"] = _posseg


def trim_silence(x, sr, ratio=0.01, pad=0.03):
    x = np.asarray(x, dtype=np.float32)
    if x.size == 0:
        return x
    a = np.abs(x)
    thr = max(float(a.max()) * ratio, 1e-4)
    idx = np.where(a > thr)[0]
    if len(idx) == 0:
        return x
    p = int(pad * sr)
    return x[max(0, int(idx[0]) - p):min(len(x), int(idx[-1]) + p)]


def to_unit_scale(audio):
    """Bring GPT-SoVITS output into [-1, 1] whatever scale it used."""
    a = np.asarray(audio, dtype=np.float32)
    peak = float(np.abs(a).max()) if a.size else 0.0
    if peak > 1.5:          # int16-scaled: writing this directly clips everything
        a = a / 32768.0
    return a


def blob_dur(blob):
    w = wave.open(io.BytesIO(blob))
    d = w.getnframes() / float(w.getframerate())
    w.close()
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True, help="GPT-SoVITS source tree")
    ap.add_argument("--texts", required=True, help="TSV: idx<TAB>id<TAB>dur<TAB>text")
    ap.add_argument("--base", required=True, help="voice pack used for target durations")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--gpt-weights", required=True)
    ap.add_argument("--sovits-weights", required=True)
    ap.add_argument("--ref-audio", required=True)
    ap.add_argument("--prompt-text", required=True, help="transcript of --ref-audio")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tolerance", type=float, default=0.12)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    repo = os.path.abspath(args.repo)
    os.chdir(repo)
    sys.path.insert(0, repo)
    sys.path.insert(0, os.path.join(repo, "GPT_SoVITS"))

    import soundfile as sf
    import torch
    import torchaudio

    def _sf_load(path, *a, **kw):
        data, sr = sf.read(path, dtype="float32", always_2d=True)
        return torch.from_numpy(data.T.copy()), sr

    torchaudio.load = _sf_load      # newer torchaudio demands TorchCodec

    ensure_jieba_fast()
    from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config

    cfg = {
        "device": args.device,
        "is_half": args.device == "cuda",
        "version": "v2",
        "t2s_weights_path": os.path.abspath(args.gpt_weights),
        "vits_weights_path": os.path.abspath(args.sovits_weights),
        "cnhuhbert_base_path": os.path.join(repo, "GPT_SoVITS", "pretrained_models", "chinese-hubert-base"),
        "bert_base_path": os.path.join(repo, "GPT_SoVITS", "pretrained_models", "chinese-roberta-wwm-ext-large"),
    }
    print("loading model on %s ..." % args.device, flush=True)
    tts = TTS(TTS_Config(cfg))
    print("ready", flush=True)

    # texts keyed by pack index
    texts = {}
    for line in open(args.texts, encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if len(p) >= 4:
            texts[int(p[0])] = p[3].strip()

    data, recs = cv.read_pack(args.base)
    spans = cv.spans_of(data, recs)

    rows = []
    todo = [i for i in range(len(recs)) if texts.get(i)]
    if args.limit:
        todo = todo[:args.limit]
    print("clips with text:", len(todo), flush=True)

    for n, i in enumerate(todo, 1):
        text = texts[i]
        target = blob_dur(cv.clip_at(data, recs[i], spans[i]))
        speed, best = 1.0, None
        for _ in range(2):
            inputs = {
                "text": text, "text_lang": "zh",
                "ref_audio_path": os.path.abspath(args.ref_audio),
                "prompt_text": args.prompt_text, "prompt_lang": "zh",
                "top_k": 15, "top_p": 1, "temperature": 1, "text_split_method": "cut5",
                "batch_size": 1, "speed_factor": speed, "seed": args.seed,
            }
            sr, audio = list(tts.run(inputs))[-1]
            audio = trim_silence(to_unit_scale(audio), sr)
            d = len(audio) / sr
            best = (sr, audio, d, speed)
            if target <= 0 or abs(d - target) / target <= args.tolerance:
                break
            speed = max(0.75, min(1.5, speed * d / target))

        sr, audio, d, used = best
        sf.write(os.path.join(args.outdir, "%03d.wav" % i), audio, sr)
        rows.append(dict(index=i, id="0x%04X" % recs[i]["id"], text=text,
                         orig_dur=round(target, 2), new_dur=round(d, 2),
                         speed=round(used, 2), ratio=round(d / target, 2) if target > 0 else ""))
        if n % 10 == 0 or n == len(todo):
            print("  %d/%d idx=%d %.2fs (target %.2fs, speed %.2f)" % (n, len(todo), i, d, target, used), flush=True)
            with open(os.path.join(args.outdir, "report.csv"), "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)

    print("done:", len(rows))


if __name__ == "__main__":
    main()
