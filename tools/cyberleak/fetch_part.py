#!/usr/bin/env python3
"""Fetch one file out of the Cyberleek GTA 6 Xbox build zips on archive.org.

Lists:   python3 tool/fetch_part.py --list
Fetch:   python3 tool/fetch_part.py data/ttdb/maps/ttdb_maps_0_7.ttpf
Writes to build/cyberleak/files/<name> (outside git).
"""
import argparse
import csv
import os
import struct
import sys
import urllib.request
import zlib

IDX = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(IDX))
PARTS = os.path.join(IDX, "parts.csv")
MANIFEST = os.path.join(IDX, "manifest.tsv")
OUT = os.path.join(ROOT, "build", "cyberleak", "files")


def load_parts():
    with open(PARTS, newline="") as f:
        return list(csv.DictReader(f))


def rng(url, a, b, tries=6):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"Range": "bytes=%d-%d" % (a, b)})
            return urllib.request.urlopen(req, timeout=300).read()
        except Exception as ex:  # retry on reset / short read
            last = ex
    raise last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name", nargs="?")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()

    parts = load_parts()
    if a.list:
        with open(MANIFEST) as f:
            for line in f:
                print(line.rstrip("\n"))
        return

    if not a.name:
        ap.error("give a file name or --list")
    key = a.name.strip().lstrip("/")
    rows = {}
    with open(MANIFEST) as f:
        next(f)  # header
        for line in f:
            p, name, usize, csize, crc, off, method = line.rstrip("\n").split("\t")
            rows.setdefault(name, []).append((p, int(usize), int(csize), crc, int(off)))
    if key not in rows:
        sys.exit("no such entry: %s" % key)
    part, usize, csize, crc, off = rows[key][0]

    with open(PARTS) as f:
        pinfo = {r["part"]: r for r in csv.DictReader(f)}
    url = pinfo[part]["url"]

    # local header: read name length and extra length first, then the stream
    head = rng(url, off, off + 30 + 4096)
    if head[:4] != b"PK\x03\x04":
        sys.exit("bad local header at %d" % off)
    nlen, elen = struct.unpack("<HH", head[26:30])
    start = off + 30 + nlen + elen
    comp = csize  # central directory compressed size includes the local header
    out = os.path.join(a.out, *key.split("/"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if key.lower().endswith((".ttpf", ".rpf", ".rpf/")) and comp > 0:
        # ttpfs are stored size-only anyway; inflate if method is 8
        method = struct.unpack("<H", head[8:10])[0]
        if method == 8:
            data = zlib.decompressobj(-15)
            done = 0
            with open(out, "wb") as o:
                for pos in range(start, start + comp, 64 << 20):
                    chunk = rng(url, pos, min(pos + (64 << 20), start + comp) - 1)
                    o.write(data.decompress(chunk))
                    done += len(chunk)
                    print("\r%d / %d" % (done, comp), end="", flush=True)
                o.write(data.flush())
            print()
            raw = os.path.getsize(out)
            if raw != usize:
                sys.exit("size mismatch: got %d, want %d" % (raw, usize))
            sys.exit(0)
    # stored / deflate: stream it
    method = struct.unpack("<H", head[8:10])[0]
    with open(out, "wb") as o:
        if method == 0:
            done = 0
            for pos in range(start, start + comp, 64 << 20):
                chunk = rng(url, pos, min(pos + (64 << 20), start + comp) - 1)
                o.write(chunk)
                done += len(chunk)
                print("\r%d / %d" % (done, comp), end="", flush=True)
        else:
            d = zlib.decompressobj(-15)
            done = 0
            for pos in range(start, start + comp, 64 << 20):
                chunk = rng(url, pos, min(pos + (64 << 20), start + comp) - 1)
                o.write(d.decompress(chunk))
                done += len(chunk)
                print("\r%d / %d" % (done, comp), end="", flush=True)
            o.write(d.flush())
    print()
    raw = os.path.getsize(out)
    if raw != usize:
        sys.exit("size mismatch: got %d, want %d" % (raw, usize))
    print("saved", out, raw)


if __name__ == "__main__":
    main()
