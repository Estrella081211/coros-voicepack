"""COROS PACE 4 voice-resource container toolkit.

Verified layout (90_full_voice_resource_cn.bin, byte-exact round trip):
  0x000..0x033   header, magic b"HF"
  0x034..        index: N * 12 bytes  <I off, H len16, H const, H id, H pad>
                 zero padded up to 0x8000
  0x8000..0x800F 16 bytes (zero)
  0x8010..EOF    concatenated RIFF/WAVE blobs

Per-clip real length:
  span   = bytes from this clip's wav start to the next clip's wav start
  len16  = span % 65536          (u16 field, truncates anything >= 64 KiB)
  const  = 0x1000 + span // 65536  (number of 64 KiB blocks, and the real length fixup)

Commands:
  info    <pack>
  extract <pack> <outdir>
  verify  <pack> <outdir>          # rebuild from the extracted clips, must be byte-exact
  repack  <pack> <out> --map m.json   # m.json: {"<index>": "<path to wav>"}
"""
import struct
import sys
import os
import json
import wave

TABLE = 0x34
PAYLOAD = 0x8000
SHIFT = 16
BLOCK = 65536
FMT = (1, 1, 24000, 48000, 2, 16)   # pcm, mono, 24 kHz, byte rate, block align, bits


def read_pack(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] != b"HF":
        raise ValueError("not an HF container: %r" % data[:4])
    recs = []
    off = TABLE
    while off + 12 <= PAYLOAD:
        o, ln, cst, cid, pad = struct.unpack_from("<IHHHH", data, off)
        if o == 0 and ln == 0:
            break
        recs.append({"off": o, "len16": ln, "const": cst, "id": cid, "pad": pad})
        off += 12
    return data, recs


def spans_of(data, recs):
    size = len(data)
    out = []
    for i, r in enumerate(recs):
        nxt = recs[i + 1]["off"] if i + 1 < len(recs) else size - SHIFT
        out.append(nxt - r["off"])
    return out


def len_const(span):
    blocks, rem = divmod(span, BLOCK)
    return rem, 0x1000 + blocks


def clip_at(data, rec, span):
    s = rec["off"] + SHIFT
    return data[s:s + span]


def wav_info(blob):
    if blob[:4] != b"RIFF" or blob[8:12] != b"WAVE":
        return None
    total = struct.unpack_from("<I", blob, 4)[0] + 8
    afmt, ch, rate, brate, align, bits = struct.unpack_from("<HHIIHH", blob, 20)
    return dict(total=total, fmt=afmt, channels=ch, rate=rate, bits=bits,
                seconds=(total - 44) / float(brate))


def build(header, ids, pads, blobs, tail_pad, prefix):
    """Assemble a container from clips: offsets and len/const are recomputed."""
    out = bytearray(header)
    table = bytearray()
    o = PAYLOAD
    for cid, pad, blob in zip(ids, pads, blobs):
        ln, cst = len_const(len(blob))
        table += struct.pack("<IHHHH", o, ln, cst, cid, pad)
        o += len(blob)
    out += table
    if len(out) > PAYLOAD:
        raise ValueError("index table exceeds payload base")
    out += bytes(PAYLOAD - len(out))
    out += prefix
    for blob in blobs:
        out += blob
    return bytes(out)


def check_wav(blob):
    w = wav_info(blob)
    if w is None:
        raise ValueError("not a RIFF/WAVE blob")
    got = (w["fmt"], w["channels"], w["rate"], w["bits"])
    want = (FMT[0], FMT[1], FMT[2], FMT[5])
    if got != want:
        raise ValueError("wrong audio format %s, need pcm/mono/24000/16" % (got,))
    if w["total"] != len(blob):
        raise ValueError("RIFF size %d != blob size %d" % (w["total"], len(blob)))


def cmd_info(path):
    data, recs = read_pack(path)
    spans = spans_of(data, recs)
    print("file    :", path)
    print("size    : %d (0x%X)" % (len(data), len(data)))
    print("records :", len(recs))
    ok = bad = 0
    total = 0.0
    for r, sp in zip(recs, spans):
        blk = clip_at(data, r, sp)
        w = wav_info(blk)
        if w and w["total"] == len(blk):
            ok += 1
            total += w["seconds"]
        else:
            bad += 1
    print("valid clips: %d / %d" % (ok, len(recs)))
    print("audio      : %.1f s (%.2f min)" % (total, total / 60))
    print("header     :", data[:TABLE].hex())
    print("id range   : 0x%04X .. 0x%04X" % (min(r["id"] for r in recs), max(r["id"] for r in recs)))


def cmd_extract(path, outdir):
    data, recs = read_pack(path)
    spans = spans_of(data, recs)
    os.makedirs(outdir, exist_ok=True)
    listing = []
    for i, (r, sp) in enumerate(zip(recs, spans)):
        blob = clip_at(data, r, sp)
        w = wav_info(blob)
        name = "%03d_id%04X.wav" % (i, r["id"])
        with open(os.path.join(outdir, name), "wb") as f:
            f.write(blob)
        listing.append(dict(index=i, id="0x%04X" % r["id"], off="0x%X" % r["off"],
                            bytes=len(blob), sec=round(w["seconds"], 2) if w else None,
                            file=name))
    with open(os.path.join(outdir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(listing, f, ensure_ascii=False, indent=1)
    print("extracted %d clips -> %s" % (len(listing), outdir))


def cmd_verify(path, indir):
    data, recs = read_pack(path)
    spans = spans_of(data, recs)
    blobs = []
    for i, r in enumerate(recs):
        p = os.path.join(indir, "%03d_id%04X.wav" % (i, r["id"]))
        with open(p, "rb") as f:
            blobs.append(f.read())
    tail_pad = data[TABLE + 12 * len(recs):PAYLOAD]
    prefix = data[PAYLOAD:PAYLOAD + SHIFT]
    rebuilt = build(data[:TABLE], [r["id"] for r in recs], [r["pad"] for r in recs],
                    blobs, tail_pad, prefix)
    same = rebuilt == data
    print("rebuilt: %d bytes, original: %d bytes" % (len(rebuilt), len(data)))
    print("BYTE-EXACT:", same)
    if not same:
        for i in range(min(len(rebuilt), len(data))):
            if rebuilt[i] != data[i]:
                print("first diff 0x%X orig=%02X new=%02X" % (i, data[i], rebuilt[i]))
                break
    return 0 if same else 1


def cmd_repack(path, out, mapping_path):
    data, recs = read_pack(path)
    spans = spans_of(data, recs)
    with open(mapping_path, encoding="utf-8-sig") as f:
        mapping = json.load(f)
    blobs = []
    for i, (r, sp) in enumerate(zip(recs, spans)):
        key = str(i)
        if key in mapping:
            with open(mapping[key], "rb") as f:
                blob = f.read()
            check_wav(blob)
            blobs.append(blob)
        else:
            blobs.append(clip_at(data, r, sp))
    tail_pad = data[TABLE + 12 * len(recs):PAYLOAD]
    prefix = data[PAYLOAD:PAYLOAD + SHIFT]
    new = build(data[:TABLE], [r["id"] for r in recs], [r["pad"] for r in recs],
                blobs, tail_pad, prefix)
    with open(out, "wb") as f:
        f.write(new)
    print("wrote %s: %d bytes (original %d), %d clip(s) replaced"
          % (out, len(new), len(data), len(mapping)))


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "info":
        cmd_info(argv[2])
    elif cmd == "extract":
        cmd_extract(argv[2], argv[3])
    elif cmd == "verify":
        return cmd_verify(argv[2], argv[3])
    elif cmd == "repack":
        return cmd_repack(argv[2], argv[3], argv[4])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
