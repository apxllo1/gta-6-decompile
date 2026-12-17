#!/usr/bin/env python3
"""Download one large entry of the Cyberleek zips in slices, not whole zips.

    python3 tools/cyberleak/fetch_big.py textures.rpf
    python3 tools/cyberleak/fetch_big.py textures.rpf 8      # 8 MB slices

Each slice is one range request (default 16 MB), so a 183 MB rpf is a few
dozen requests. Output goes to tools/cyberleak/big/<name> (gitignored).
"""
import argparse
import csv
import os
import struct
import sys
import urllib.request
import zlib

IDX = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(IDX, "big")
SLICE = 16 << 20


def rng(url, a, b, tries=8):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"Range": "bytes=%d-%d" % (a, b)})
            return urllib.request.urlopen(req, timeout=300).read()
        except Exception as ex:
            last = ex
    raise last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("slice_mb", nargs="?", type=float, default=16)
    a = ap.parse_args()
    slice_bytes = int(a.slice_mb * (1 << 20))

    rows = []
    with open(os.path.join(IDX, "manifest.tsv")) as f:
        for line in f.read().splitlines()[1:]:
            p, name, size, comp, crc, off, method = line.split("\t")
            if name == a.name:
                rows.append((p, name, int(size), int(comp), int(crc, 16), int(off)))
    if not rows:
        sys.exit("not in manifest: %s" % a.name)
    part, name, usize, csize, crc, off = rows[0]
    with open(os.path.join(IDX, "parts.csv")) as f:
        url = {r["part"]: r["url"] for r in csv.DictReader(f)}[part]

    head = rng(url, off, off + 30 + 4096)
    nlen, elen = struct.unpack("<HH", head[26:30])
    start = off + 30 + nlen + elen
    method = struct.unpack("<H", head[8:10])[0]
    out = os.path.join(OUT, *name.split("/"))
    os.makedirs(os.path.dirname(out), exist_ok=True)

    d = zlib.decompressobj(-15) if method == 8 else None
    done = 0
    crc_run = 0
    with open(out, "wb") as o:
        for pos in range(start, start + csize, slice_bytes):
            chunk = rng(url, pos, min(pos + slice_bytes, start + csize) - 1)
            data = d.decompress(chunk) if d else chunk
            o.write(data)
            done += len(chunk)
            print("\r%d / %d (%.0f%%)" % (done, csize, 100.0 * done / csize), end="", flush=True)
        if d:
            o.write(d.flush())
    print()
    raw = os.path.getsize(out)
    crc_run = zlib.crc32(open(out, "rb").read()) & 0xffffffff
    ok = raw == usize and crc_run == crc
    print("saved %s %d bytes crc %s" % (out, raw, "ok" if ok else "MISMATCH"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
