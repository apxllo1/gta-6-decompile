# Cyberleek GTA 6 build — archive index

Index and fetch helper for the leaked Xbox build archive `20261130_20261130_1250`
on archive.org. Game files stay out of git; they would break GitHub limits.

## Source

- archive item: https://archive.org/details/20261130_20261130_1250
- build: `GTA6.Xbox.v1.0.2.1-CYBERLEEK` (game exe `game_scarlett_master.exe`, dev family `Scarlett`)
- 213.3 GB over five zip parts. Serve `PART1.zip` .. `PART5.zip` from the item.

The zips use ZIP64 data descriptors. You do not need to download a whole zip.
Each zip stores its central directory minus the zip64 tail; ask for the
directory, then pull one file at a time with `tools/cyberleak/fetch_part.py`.

## Save locally

```
python3 tools/cyberleak/fetch_part.py data/ttdb/maps/ttdb_maps_0_7.ttpf
```

Run from the repo root. It writes the extracted file under
`build/cyberleak/files/` and prints the size. Pass `--list` to see every
entry with compressed and real sizes.

Neither the zips nor the extracted files are committed. Keep game data in a
separate local folder, or attach a storage bucket to the archive item.

## Files

- `manifest.tsv`: every upper entry from all five parts, with the byte range
  inside its zip (`part`, `name`, `real_size`, `compressed_size`, `crc32`,
  `offset_in_zip`).
- `parts.csv`: url, size and central directory offset for each part.
- `tools/cyberleak/fetch_part.py`: range download and inflate for one entry.
