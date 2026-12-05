"""Preflight checks for a COROS voice-pack replacement.

Prints one line per check and exits non-zero when a hard requirement fails.
Nothing here writes to the watch.
"""
import argparse
import importlib.util
import os
import sys


def check(label, ok, detail="", hard=True):
    mark = "OK  " if ok else ("FAIL" if hard else "WARN")
    print("  [%s] %-22s %s" % (mark, label, detail))
    return ok or not hard


def module_ok(name):
    return importlib.util.find_spec(name) is not None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", default="F:", help="mounted watch drive, e.g. F:")
    ap.add_argument("--repo", default=None, help="GPT-SoVITS source tree")
    ap.add_argument("--model-dir", default=None, help="dir holding the voice weights + reference audio")
    ap.add_argument("--gpt-weights", default=None)
    ap.add_argument("--sovits-weights", default=None)
    ap.add_argument("--ref-audio", default=None)
    ap.add_argument("--prompt-text", default=None)
    ap.add_argument("--min-vram-gb", type=float, default=6.0)
    args = ap.parse_args()

    print("== python ==")
    ok = True
    ok &= check("version >= 3.10", sys.version_info >= (3, 10), sys.version.split()[0])

    print("== packages ==")
    for m in ("numpy", "soundfile", "soxr"):
        ok &= check(m, module_ok(m), "required")

    torch_ok = module_ok("torch")
    cuda_ok = False
    vram = 0.0
    if torch_ok:
        import torch
        cuda_ok = torch.cuda.is_available()
        if cuda_ok:
            vram = torch.cuda.get_device_properties(0).total_memory / 1024 ** 3
        detail = "%s, cuda=%s" % (torch.__version__, cuda_ok)
        if cuda_ok:
            detail += ", vram=%.1fGB, capability=%s" % (vram, torch.cuda.get_device_capability(0))
        ok &= check("torch", torch_ok, detail)
        if cuda_ok and vram < args.min_vram_gb:
            check("vram", False, "%.1fGB < %.1fGB, consider --device cpu" % (vram, args.min_vram_gb),
                  hard=False)
    else:
        ok &= check("torch", False, "required for TTS (skip only if audio is supplied)")

    print("== watch ==")
    drive = args.watch if args.watch.endswith(("\\", "/")) else args.watch + os.sep
    res = os.path.join(drive, "Voice resource")
    watch_ok = os.path.isdir(res)
    target = os.path.join(res, "90_full_voice_resource_cn.bin")
    if watch_ok and os.path.isfile(target):
        size = os.path.getsize(target)
        ok &= check("watch", True, "%s  %d bytes" % (target, size))
    else:
        ok &= check("watch", False, "expected %s" % target)

    print("== GPT-SoVITS ==")
    if args.repo:
        has_core = os.path.isdir(os.path.join(args.repo, "GPT_SoVITS", "TTS_infer_pack"))
        ok &= check("repo", has_core, args.repo)
        pre = os.path.join(args.repo, "GPT_SoVITS", "pretrained_models")
        for enc in ("chinese-hubert-base", "chinese-roberta-wwm-ext-large"):
            ok &= check(enc, os.path.isdir(os.path.join(pre, enc)), os.path.join(pre, enc))
    else:
        check("repo", False, "not provided (required unless audio is already generated)", hard=False)

    print("== voice model ==")
    picks = {
        "gpt weights": args.gpt_weights or (os.path.join(args.model_dir, "gpt.ckpt") if args.model_dir else None),
        "sovits weights": args.sovits_weights or (os.path.join(args.model_dir, "sovits.pth") if args.model_dir else None),
        "ref audio": args.ref_audio or (os.path.join(args.model_dir, "ref.wav") if args.model_dir else None),
    }
    for label, p in picks.items():
        if p is None:
            check(label, False, "not provided", hard=False)
            continue
        ok &= check(label, os.path.isfile(p), p if os.path.isfile(p) else "missing: " + p)
    if args.prompt_text:
        print("  [OK  ] %-22s %r" % ("prompt text", args.prompt_text[:40]))

    print("\nresult:", "READY" if ok else "NOT READY")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
