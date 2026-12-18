#!/usr/bin/env python3
"""Download one large entry of the Cyberleek zips in slices, not whole zips.

    python3 tools/cyberleak/fetch_big.py textures.rpf
    python3 tools/cyberleak/fetch_big.py textures.rpf 8      # 8 MB slices

Each slice is one range request (default 16 MB) and is flushed to disk
before the next one starts. Progress lives in <name>.part and <name>.json
inside tools/cyberleak/big/; a killed pull resumes from the last finished
slice when you run the same command again. The finished file is renamed into
place only after the size and CRC match the manifest. Entries stored with
deflate cannot seek mid-stream, so they always start over.
"""
import argparse
import csv
import json
import os
import struct
import sys
import urllib.request
import zlib  # crc32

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
    ap.add_argument("--reset", action="store_true")
    a = ap.parse_intermixed_args()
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

    # The manifest offset is the central-directory local-header offset and can be
    # a few bytes off (peds_loose.ttpf: 88 past the real header). Search around
    # it for the local header carrying this name, and refuse anything else.
    w = 8192
    head = rng(url, max(0, off - w), off + w + 30 + 4096)
    base = max(0, off - w)
    want = name.encode()
    hdr = None
    pos = 0
    while True:
        i = head.find(b"PK\x03\x04", pos)
        if i < 0:
            break
        pos = i + 1
        hnlen, helen = struct.unpack("<HH", head[i + 26:i + 30])
        if hnlen != len(want) or head[i + 30:i + 30 + hnlen] != want:
            continue
        if i + 30 + hnlen > len(head):
            continue
        hn = head[i + 30:i + 30 + hnlen]
        huf = head[i + 18:i + 22] and struct.unpack("<I", head[i + 18:i + 22])[0]
        hus = struct.unpack("<I", head[i + 22:i + 26])[0]
        hcrc = struct.unpack("<I", head[i + 14:i + 18])[0]
        hmeth = struct.unpack("<H", head[i + 8:i + 10])[0]
        if hn == want and (huf == csize or huf == 0xffffffff) and (hus in (usize, 0xffffffff)) and hmeth in (0, 8) and (hcrc in (crc, 0)):
            hdr = i
            break
    if hdr is None:
        sys.exit("no local header for %s near %d (searched %d bytes); manifest offset is stale or the entry is gone" % (name, off, len(head)))
    off = base + hdr
    nlen, elen = struct.unpack("<HH", head[hdr + 26:hdr + 30])
    start = off + 30 + nlen + elen
    method = struct.unpack("<H", head[hdr + 8:hdr + 10])[0]
    out = os.path.join(OUT, *name.split("/"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    part_path = out + ".part"
    state_path = out + ".json"
    key = [part, name, usize, csize, crc, start, method]

    state = None
    if method == 0 and not a.reset and os.path.exists(part_path) and os.path.exists(state_path):
        try:
            state = json.load(open(state_path))
        except Exception:
            state = None
        if state and (state.get("key") != key or state.get("done", 0) > csize
                      or os.path.getsize(part_path) < state.get("done", 0)):
            state = None
        if state and state.get("done") == csize:
            state = None  # a full .part that failed crc before: start over

    if state is None:
        for p in (part_path, state_path):
            if os.path.exists(p):
                os.remove(p)
        state = {"key": key, "done": 0, "crc": 0, "slices": 0}
        open(part_path, "wb").close()
        json.dump(state, open(state_path, "w"))
        print("start %s %d bytes" % (name, csize))
    else:
        print("resuming %s at %d / %d (%.0f%%)" % (name, state["done"], csize,
                                                   100.0 * state["done"] / csize))

    d = zlib.decompressobj(-15) if method == 8 else None
    done = state["done"]
    crc_run = state["crc"]
    run_slices = 0
    # For a deflate entry the file holds decompressed bytes, so it must be
    # appended to. Seeking to the compressed offset "done" padded it with zeros
    # and truncated the output (peds_loose.ttpf came out 131512833 instead of
    # 135676160). Position is stated explicitly for both modes now.
    with open(part_path, "r+b" if method == 0 else "wb") as o:
        o.seek(done if method == 0 else 0)
        while done < csize:
            hi = min(done + slice_bytes, csize)
            for attempt in range(4):
                chunk = rng(url, start + done, start + hi - 1)
                if len(chunk) == hi - done:
                    break
                print("\nshort read %d of %d, retry" % (len(chunk), hi - done))
            else:
                sys.exit("gave up on slice at %d" % done)
            data = d.decompress(chunk) if d else chunk
            o.write(data)
            o.flush()
            crc_run = zlib.crc32(data, crc_run) & 0xffffffff
            done = hi
            state.update(done=done, crc=crc_run, slices=state["slices"] + 1)
            run_slices += 1
            tmp = state_path + ".tmp"
            json.dump(state, open(tmp, "w"))
            os.replace(tmp, state_path)
            print("\r%d / %d (%.0f%%)" % (done, csize, 100.0 * done / csize), end="", flush=True)
        if d:
            tail = d.flush()
            o.write(tail)
            o.flush()
            crc_run = zlib.crc32(tail, crc_run) & 0xffffffff
    print()
    raw = os.path.getsize(part_path)
    ok = raw == usize and crc_run == crc
    if not ok:
        print("MISMATCH %s: %d bytes crc %08x, want %d bytes crc %08x; run again or --reset" % (
            part_path, raw, crc_run, usize, crc))
        return 1
    os.replace(part_path, out)
    if os.path.exists(state_path):
        os.remove(state_path)
    print("saved %s %d bytes crc ok, %d slices this run" % (out, raw, run_slices))
    return 0


if __name__ == "__main__":
    sys.exit(main())
