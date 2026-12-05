"""Assemble generated clips into a COROS voice pack.

Converts clips to 24 kHz / 16-bit / mono, packs them onto the original resource, and
pads the last clip so the output is byte-for-byte the same size as the input pack.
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
        sr = w.getframerate()
        ch = w.getnchannels()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, sr


def resample(a, sr, target=24000):
    """Band-limited resample. Never decimate by rounding sample indices."""
    if sr == target:
        return a
    try:
        import soxr
        return np.asarray(soxr.resample(np.asarray(a, dtype=np.float32), sr, target), dtype=np.float32)
    except Exception:
        n = int(round(len(a) * target / float(sr)))
        xp = np.linspace(0.0, 1.0, len(a))
        xq = np.linspace(0.0, 1.0, n)
        return np.interp(xq, xp, a).astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="original pack; its size is the target size")
    ap.add_argument("--clips", required=True, help="dir with <idx>.wav from gen_tts.py")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    data, recs = cv.read_pack(args.base)
    target_size = len(data)
    spans = cv.spans_of(data, recs)

    blobs, replaced, kept = [], 0, 0
    for i, (r, sp) in enumerate(zip(recs, spans)):
        orig = cv.clip_at(data, r, sp)
        p = os.path.join(args.clips, "%03d.wav" % i)
        if os.path.isfile(p):
            a, sr = read_wav(p)
            if len(a) < 200:
                blobs.append(orig)
                kept += 1
                continue
            blobs.append(wav_bytes(resample(a, sr, 24000)))
            replaced += 1
        else:
            blobs.append(orig)
            kept += 1

    tail_pad = data[cv.TABLE + 12 * len(recs):cv.PAYLOAD]
    prefix = data[cv.PAYLOAD:cv.PAYLOAD + cv.SHIFT]

    def assemble(bs):
        return bytearray(cv.build(data[:cv.TABLE], [r["id"] for r in recs],
                                  [r["pad"] for r in recs], bs, tail_pad, prefix))

    out = assemble(blobs)
    need = target_size - len(out)
    print("assembled %d bytes, need %+d" % (len(out), need))
    if need > 0:
        b = bytearray(blobs[-1]) + bytes(need)
        struct.pack_into("<I", b, 4, len(b) - 8)
        blobs[-1] = bytes(b)
        out = assemble(blobs)
    elif need < 0:
        raise SystemExit("output exceeds target by %d bytes; shorten clips or reduce padding" % (-need))

    payload = len(out) - cv.PAYLOAD - cv.SHIFT
    struct.pack_into("<H", out, 0x0A, int(round(payload / 65536.0)))
    with open(args.out, "wb") as f:
        f.write(out)

    d2, r2 = cv.read_pack(args.out)
    s2 = cv.spans_of(d2, r2)
    ok = sum(1 for r, sp in zip(r2, s2)
             if (w := cv.wav_info(cv.clip_at(d2, r, sp))) and w["total"] == sp and w["rate"] == 24000)
    print("wrote %s  size=%d (target %d)  clips=%d valid=%d  replaced=%d kept=%d  0x0A=%d 0x14=%d" % (
        args.out, len(out), target_size, len(r2), ok, replaced, kept,
        struct.unpack_from("<H", d2, 0x0A)[0], struct.unpack_from("<H", d2, 0x14)[0]))
    if len(out) != target_size or ok != len(r2):
        sys.exit(1)


if __name__ == "__main__":
    main()
