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

Typical on-device flow (mods live on the handheld):
    adb pull /sdcard/OpenMWMods ./OpenMWMods
    dds2ktx_astc.py ./OpenMWMods
    adb push ./OpenMWMods/. /sdcard/OpenMWMods/
"""

from __future__ import annotations

import argparse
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


def main() -> int:
    p = argparse.ArgumentParser(description="Convert DDS textures to KTX (ASTC).")
    p.add_argument("dirs", nargs="+", type=Path, help="directories to walk for .dds files")
    p.add_argument("--dry-run", action="store_true", help="list files without converting")
    p.add_argument("--block", default="6x6", choices=sorted(ASTC_BLOCKS), help="ASTC block size (default 6x6)")
    p.add_argument("--quality", default="medium", choices=sorted(ASTC_QUALITIES), help="astcenc quality preset")
    p.add_argument("--min-kb", type=int, default=0, help="only convert .dds files larger than this many KiB")
    p.add_argument("--force", action="store_true", help="reconvert even if a .ktx already exists")
    args = p.parse_args()

    magick = require("magick", "brew install imagemagick")
    astcenc = require("astcenc", "build from https://github.com/ARM-software/astc-encoder")
    del magick, astcenc  # presence checked; subprocess calls use the names directly

    dds_files: list[Path] = []
    for d in args.dirs:
        if not d.is_dir():
            sys.exit(f"error: not a directory: {d}")
        dds_files.extend(sorted(d.rglob("*.dds")))

    total = skipped = converted = failed = 0
    for dds in dds_files:
        total += 1
        size_kb = dds.stat().st_size // 1024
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

        try:
            with tempfile.TemporaryDirectory() as td:
                png = Path(td) / "decoded.png"
                decode_dds(dds, png)
                encode_astc_ktx(png, ktx, args.block, args.quality)
            print(f"[ok] {dds}")
            converted += 1
        except subprocess.CalledProcessError as e:
            print(f"[fail] {dds}: {e}", file=sys.stderr)
            failed += 1

    print(f"\ndone: {total} dds, {converted} converted, {skipped} skipped, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
