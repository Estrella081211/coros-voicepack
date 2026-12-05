"""Rewrite Arabic numerals in a clip-text table as Chinese characters.

GPT-SoVITS's text frontend parses a bare number as a decimal fraction:
"6" -> 零点六, "60" -> 零点六零, "1万" -> 零点一万, "100" -> 幺零零.
Spelling the numbers out avoids that entirely.

Input/output: TSV with idx in column 0 and text in column 3.
"""
import argparse
import re
import sys

DIG = "零一二三四五六七八九"
UNITS = ("小时", "分", "秒")


def num2cn(n):
    if n < 0:
        return "负" + num2cn(-n)
    if n < 10:
        return DIG[n]
    if n < 20:
        return "十" + (DIG[n % 10] if n % 10 else "")
    if n < 100:
        return DIG[n // 10] + "十" + (DIG[n % 10] if n % 10 else "")
    if n < 1000:
        s, r = DIG[n // 100] + "百", n % 100
        if r == 0:
            return s
        return s + ("零" + DIG[r] if r < 10 else num2cn(r))
    if n < 10000:
        s, r = DIG[n // 1000] + "千", n % 1000
        if r == 0:
            return s
        return s + ("零" + num2cn(r) if r < 100 else num2cn(r))
    if n < 100000:
        s, r = DIG[n // 10000] + "万", n % 10000
        if r == 0:
            return s
        return s + ("零" + num2cn(r) if r < 1000 else num2cn(r))
    return str(n)


def convert(text):
    t = text.strip()
    m = re.fullmatch(r"(\d+)", t)
    if m:
        return num2cn(int(m.group(1)))
    m = re.fullmatch(r"(\d+)万", t)
    if m:
        return num2cn(int(m.group(1))) + "万"
    for u in UNITS:
        m = re.fullmatch(r"(\d+)" + u, t)
        if m:
            return num2cn(int(m.group(1))) + u
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", dest="dst", required=True)
    args = ap.parse_args()

    lines, changed, total = [], 0, 0
    for line in open(args.src, encoding="utf-8-sig"):
        p = line.rstrip("\n").split("\t")
        if len(p) < 4:
            continue
        total += 1
        cn = convert(p[3])
        if cn:
            p[3] = cn
            changed += 1
        lines.append("\t".join(p))

    with open(args.dst, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("converted %d of %d rows -> %s" % (changed, total, args.dst))


if __name__ == "__main__":
    sys.exit(main())
