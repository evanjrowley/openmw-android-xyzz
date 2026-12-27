#!/usr/bin/env python3
"""Convert Morrowind mod DDS textures to KTX (ASTC) for the OpenMW Android port.

Why
---
The port's gl4es/GLES renderer cannot use S3TC (DXT) compressed textures, so
`OPENMW_DECOMPRESS_TEXTURES=1` (android_main.cpp) decompresses every DDS texture
into uncompressed RGBA in RAM -- roughly 4-6x its on-disk size. With large
landmass mods (Tamriel Rebuilt, Project Cyrodiil, Skyrim: HotN) plus HD texture
packs this tips a 7 GB handheld past its memory ceiling and the OS OOM-kills the
process.

Patch `0025-android-ktx-astc-texture-variants.patch` makes OpenMW prefer a
`.ktx` (ASTC) sibling over a `.dds` when both exist, and the engine loads ASTC
compressed (Adreno GLES supports ASTC natively -- see `checkSupported()` in
`components/resource/imagemanager.cpp`). Converting the mods' DDS files to ASTC
therefore removes the decompression multiplier.

This script walks a mod directory and, for every `.dds`, emits a `.ktx` (ASTC)
in the same directory. It is idempotent and safe to re-run.

Requirements (checked at startup)
---------------------------------
* `magick`  -- ImageMagick 7 (``brew install imagemagick``); decodes DDS (DXT1/3/5).
* `astcenc` -- ARM's ASTC encoder (https://github.com/ARM-software/astc-encoder);
  compresses RGBA to ASTC and wraps it in a KTX1 container.

Usage
-----
    # dry run: report what would be converted
    dds2ktx_astc.py --dry-run /path/to/OpenMWMods

    # convert everything (6x6 blocks, medium quality)
    dds2ktx_astc.py /path/to/OpenMWMods

    # aggressive compression (smaller RAM, lower quality) + only large files
    dds2ktx_astc.py --block 8x8 --quality fast --min-kb 64 /path/to/OpenMWMods

Typical on-device flow (mods live on the handheld; use tarballs so you don't
push 20k+ files one round-trip each):

    # 1. Pull just the .dds files as a tarball
    adb shell 'cd /sdcard/OpenMWMods && find . -name "*.dds" > /sdcard/dds_list.txt && tar -cf /sdcard/dds.tar -T /sdcard/dds_list.txt'
    adb pull /sdcard/dds.tar ./dds.tar
    mkdir mods && tar -xf dds.tar -C mods

    # 2. Convert (parallel; add --block 8x8 for more aggressive compression)
    dds2ktx_astc.py mods

    # 3. Push only the .ktx files back. IMPORTANT: set COPYFILE_DISABLE=1 when
    # tarring on macOS, otherwise macOS tar injects AppleDouble "._foo.ktx"
    # metadata files -- they double the file count on the device and pollute
    # the VFS with junk.
    cd mods && find . -name '*.ktx' > /tmp/ktx_list.txt
    COPYFILE_DISABLE=1 tar -cf /tmp/ktx.tar -T /tmp/ktx_list.txt
    adb push /tmp/ktx.tar /sdcard/ktx.tar
    adb shell 'cd /sdcard/OpenMWMods && tar -xf /sdcard/ktx.tar && rm /sdcard/ktx.tar'
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ASTC_BLOCKS = {"4x4", "5x4", "5x5", "6x5", "6x6", "8x5", "8x6", "8x8", "10x8", "10x10", "12x10", "12x12"}
ASTC_QUALITIES = {"fastest", "fast", "medium", "thorough", "exhaustive"}


def require(tool: str, hint: str) -> str:
    path = shutil.which(tool)
    if path is None:
        sys.exit(f"error: required tool '{tool}' not found on PATH.\n  install: {hint}")
    return path


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def decode_dds(dds: Path, png: Path) -> None:
    # ImageMagick decodes DXT1/3/5 to uncompressed RGBA. `-strip` drops metadata.
    run(["magick", str(dds), "-strip", str(png)])


def encode_astc_ktx(png: Path, ktx: Path, block: str, quality: str) -> None:
    # astcenc: compress LDR (-cl), output container inferred from the .ktx suffix.
    run(["astcenc", "-cl", str(png), str(ktx), block, f"-{quality}"])


def convert_one(dds: Path, block: str, quality: str) -> tuple[Path, bool]:
    """Decode one DDS and encode it to a sibling .ktx. Returns (path, ok)."""
    ktx = dds.with_suffix(".ktx")
    try:
        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "decoded.png"
            decode_dds(dds, png)
            encode_astc_ktx(png, ktx, block, quality)
        return dds, True
    except subprocess.CalledProcessError:
        return dds, False


def main() -> int:
    p = argparse.ArgumentParser(description="Convert DDS textures to KTX (ASTC).")
    p.add_argument("dirs", nargs="+", type=Path, help="directories to walk for .dds files")
    p.add_argument("--dry-run", action="store_true", help="list files without converting")
    p.add_argument("--block", default="6x6", choices=sorted(ASTC_BLOCKS), help="ASTC block size (default 6x6)")
    p.add_argument("--quality", default="medium", choices=sorted(ASTC_QUALITIES), help="astcenc quality preset")
    p.add_argument("--min-kb", type=int, default=0, help="only convert .dds files larger than this many KiB")
    p.add_argument("--force", action="store_true", help="reconvert even if a .ktx already exists")
    p.add_argument("--jobs", type=int, default=os.cpu_count(), help="parallel conversion workers (default: CPU count)")
    args = p.parse_args()

    # The dry-run only lists/sizes files, so it works without the encoder tools.
    if not args.dry_run:
        require("magick", "brew install imagemagick")
        require("astcenc", "build from https://github.com/ARM-software/astc-encoder")

    dds_files: list[Path] = []
    for d in args.dirs:
        if not d.is_dir():
            sys.exit(f"error: not a directory: {d}")
        dds_files.extend(sorted(d.rglob("*.dds")))

    total = skipped = converted = failed = 0
    total_bytes = 0
    to_convert: list[Path] = []
    for dds in dds_files:
        total += 1
        size = dds.stat().st_size
        total_bytes += size
        size_kb = size // 1024
        if size_kb < args.min_kb:
            skipped += 1
            continue
        ktx = dds.with_suffix(".ktx")
        if ktx.exists() and not args.force:
            skipped += 1
            continue
        if args.dry_run:
            print(f"[dry-run] {dds}")
            converted += 1
            continue
        to_convert.append(dds)

    if to_convert:
        jobs = args.jobs or 1
        with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as ex:
            futures = [ex.submit(convert_one, d, args.block, args.quality) for d in to_convert]
            for i, fut in enumerate(concurrent.futures.as_completed(futures), 1):
                dds, ok = fut.result()
                if ok:
                    converted += 1
                else:
                    failed += 1
                    print(f"[fail] {dds}", file=sys.stderr, flush=True)
                if i % 500 == 0:
                    print(f"progress: {i}/{len(to_convert)}", flush=True)

    print(f"\ndone: {total} dds ({total_bytes / 1_048_576:.1f} MiB total), "
          f"{converted} converted, {skipped} skipped, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
