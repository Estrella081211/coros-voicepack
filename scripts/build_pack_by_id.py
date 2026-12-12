"""Assemble a voice pack by matching clips on the manufacturer's ID.

Same goal as build_pack.py, but clips are located through the pack's own `id` field
instead of the position in the index table. Use this whenever the target device is a
different model or firmware than the pack the clips were generated against: PACE 3 and
PACE 4 share all 551 IDs but order indices 505-537 differently, so a positional swap
puts the wrong audio on those slots.
"""
import argparse
import io
import os
import struct
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coros_voice as cv


def wav_bytes(x, sr=24000, peak=0.88):
    x = np.asarray(x, dtype=np.float32)
    m = float(np.abs(x).max())
    if m > 1e-6:
        x = x * (peak * 32767.0 / m)
    pcm = np.clip(x, -32768, 32767).astype("<i2")
    buf = io.BytesIO()
    w = wave.open(buf, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(sr)
    w.writeframes(pcm.tobytes())
    w.close()
    return buf.getvalue()


def read_wav(path):
    with wave.open(path) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, sr


def resample(a, sr, target=24000):
    if sr == target:
        return a
    try:
        import soxr
        return np.asarray(soxr.resample(np.asarray(a, dtype=np.float32), sr, target), dtype=np.float32)
    except Exception:
        n = int(round(len(a) * target / float(sr)))
        return np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(a)), a).astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="target pack; its header, order and size are kept")
    ap.add_argument("--ref", required=True, help="pack the clips were generated against")
    ap.add_argument("--clips", nargs="+", required=True, help="one or more dirs of <idx>.wav")
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-id", nargs="*", default=[], help="IDs (e.g. 0xA411) to leave untouched")
    args = ap.parse_args()

    keep = set()
    for v in args.keep_id:
        keep.add(int(v, 16) if v.lower().startswith("0x") else int(v))

    data, recs = cv.read_pack(args.base)
    target_size = len(data)
    spans = cv.spans_of(data, recs)
    _, ref_recs = cv.read_pack(args.ref)

    by_id = {}
    for ref_idx, r in enumerate(ref_recs):
        for d in args.clips:
            p = os.path.join(d, "%03d.wav" % ref_idx)
            if os.path.isfile(p):
                by_id[r["id"]] = p
                break

    print("generated clips available for %d ids" % len(by_id))

    blobs, replaced, kept, missing = [], 0, 0, []
    for r, sp in zip(recs, spans):
        orig = cv.clip_at(data, r, sp)
        p = by_id.get(r["id"])
        if p is None or r["id"] in keep:
            blobs.append(orig)
            kept += 1
            if p is None:
                missing.append(r["id"])
            continue
        a, sr = read_wav(p)
        blobs.append(wav_bytes(resample(a, sr, 24000)))
        replaced += 1

    tail_pad = data[cv.TABLE + 12 * len(recs):cv.PAYLOAD]
    prefix = data[cv.PAYLOAD:cv.PAYLOAD + cv.SHIFT]

    def assemble(bs):
        return bytearray(cv.build(data[:cv.TABLE], [r["id"] for r in recs],
                                  [r["pad"] for r in recs], bs, tail_pad, prefix))

    out = assemble(blobs)
    need = target_size - len(out)
    if need > 0:
        b = bytearray(blobs[-1]) + bytes(need)
        struct.pack_into("<I", b, 4, len(b) - 8)
        blobs[-1] = bytes(b)
        out = assemble(blobs)
    elif need < 0:
        raise SystemExit("output exceeds target by %d bytes" % (-need))

    payload = len(out) - cv.PAYLOAD - cv.SHIFT
    struct.pack_into("<H", out, 0x0A, int(round(payload / 65536.0)))
    with open(args.out, "wb") as f:
        f.write(out)

    d2, r2 = cv.read_pack(args.out)
    s2 = cv.spans_of(d2, r2)
    ok = sum(1 for r, sp in zip(r2, s2)
             if (w := cv.wav_info(cv.clip_at(d2, r, sp))) and w["total"] == sp and w["rate"] == 24000)
    print("wrote %s size=%d (target %d) clips=%d valid=%d replaced=%d kept=%d" % (
        args.out, len(out), target_size, len(r2), ok, replaced, kept))
    if missing:
        print("no clip for ids:", " ".join("0x%04X" % i for i in missing))
    if len(out) != target_size or ok != len(r2):
        sys.exit(1)


if __name__ == "__main__":
    main()
