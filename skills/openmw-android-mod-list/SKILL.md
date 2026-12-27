---
name: openmw-android-mod-list
description: Switch or trim the installed mod list on the OpenMW Android port by editing the device's external openmw.cfg. Use when changing mod lists (e.g. between modding-openmw.com lists like "I Heart Vanilla" vs "Director's Cut"), removing landmass mods, or adding/removing data= and content= entries. Also use it to back up and restore the mod configuration, and to convert mod DDS textures to KTX/ASTC so landmass-heavy lists fit in RAM.
---

# OpenMW Android — mod list management

## Overview

The mod list on this port is not managed by the app's UI for the `data=`/`content=`
lines — it lives in the **external** `openmw.cfg` on the device. This skill covers
reading it, trimming it (e.g. dropping the Tamriel Rebuilt / Project Cyrodiil /
Skyrim landmasses), and backing it up.

## The two openmw.cfg files

The engine loads both (see the startup log), and they serve different purposes:

| File | Path | Who writes it |
|---|---|---|
| Internal | `/data/data/<pkg>/files/config/openmw.cfg` | the app regenerates it each launch (base game only: `content=Morrowind/Tribunal/Bloodmoon.esm`) |
| **External** | `/sdcard/omw_nightly_052/config/openmw.cfg` | the user / mod installer — holds the real mod list |

**The external file is the source of truth for mods.** The app does not
regenerate it (it only creates it once with a comment if missing), so you can
edit it directly and it persists.

## How to read it

```bash
adb shell grep -E '^data=|^content=' /sdcard/omw_nightly_052/config/openmw.cfg
```

- `data=` lines point to mod *directories* under `/storage/emulated/0/OpenMWMods/<Category>/<Mod>/<subfolder>`.
- `content=` lines name plugin *files* (`*.esm`, `*.esp`, `*.omwaddon`, `*.omwscripts`).

## How to switch or trim a list

1. **Back up first** — always, so you can revert:
   ```bash
   adb shell cat /sdcard/omw_nightly_052/config/openmw.cfg | tr -d '\r' > openmw.cfg.backup
   ```
2. Pull the file locally, filter out the mods to remove, push it back:
   ```bash
   adb shell cat /sdcard/omw_nightly_052/config/openmw.cfg | tr -d '\r' > /tmp/omw.cfg
   # edit: delete the data= and content= lines for the mods you're dropping
   adb push /tmp/omw.cfg /sdcard/omw_nightly_052/config/openmw.cfg
   ```
3. Restart the app (force-stop) and verify no removed `content=` lines remain.

The pattern to remove a *landmass and its dependencies* is to drop both its
`data=` directory lines and its `content=` plugin lines — for example, dropping
Tamriel Rebuilt also means dropping `Tamriel_Data.esm`, `TR_Mainland.esm`,
`tamrielrebuilt.omwscripts`, `FaceliftforTamrielData`, the TR soundtrack, and any
TR-only patches (e.g. `MorrowindInteriorsProject_TR.ESP`).

## Consequences to expect

- **Old saves will warn** about missing content files (they were made under the
  larger list). The save still loads if the character is in base-game cells;
  otherwise start fresh.
- **`navmesh.db` becomes stale** (built for the old landmasses). With
  `[Navigator] enable = false` it isn't used, so it's just dead disk space.

## Where the lists come from

modding-openmw.com publishes curated lists. The two relevant here:

- **"I Heart Vanilla"** (25 mods) — vanilla + QoL/visual fixes, no new landmass.
- **"I Heart Vanilla: Director's Cut"** (39 mods) — the above *plus* Tamriel
  Rebuilt, Project Cyrodiil, Skyrim: Home of the Nords, and their dependencies.

The landmasses are what drive memory up on a 7 GB handheld. Trimming to the
vanilla list is one option, but the real fix that lets you keep the landmasses
is converting the DDS textures to KTX/ASTC (next section) — that drops loaded
texture RAM ~4-6x and makes "Director's Cut" fully playable.

## Texture conversion (ASTC) for landmasses

The port's gl4es/GLES renderer can't use S3TC (DXT) compressed textures, so
`OPENMW_DECOMPRESS_TEXTURES=1` software-decompresses every DDS into ~4-6x the
RAM. On a 7 GB device that's what OOM-kills the game when it loads dense
landmass cells (Old Ebonheart, Vivec, Anvil).

Patch `0025-android-ktx-astc-texture-variants` (in the repo's
`buildscripts/patches/openmw-0.52/`) makes the engine prefer a `.ktx` (ASTC)
sibling over a `.dds` when both exist, and Adreno GLES loads ASTC *compressed*
— so no decompression. Converting the mods' DDS files to ASTC is what makes the
"Director's Cut" landmasses fit in RAM.

Converter: `buildscripts/tool/dds2ktx_astc.py` (requires `magick` via
`brew install imagemagick` and `astcenc` from
https://github.com/ARM-software/astc-encoder). It is parallel (`--jobs`),
idempotent, and `--dry-run` works without the tools.

```bash
# 1. Pull just the .dds files as a tarball
adb shell 'cd /sdcard/OpenMWMods && find . -name "*.dds" > /sdcard/dds_list.txt && tar -cf /sdcard/dds.tar -T /sdcard/dds_list.txt'
adb pull /sdcard/dds.tar ./dds.tar && mkdir mods && tar -xf dds.tar -C mods

# 2. Convert (default 6x6 -medium; --block 8x8 = more RAM saved, lower quality)
dds2ktx_astc.py mods

# 3. Push only the .ktx back. COPYFILE_DISABLE=1 stops macOS tar injecting
#    AppleDouble "._foo.ktx" junk that doubles the file count.
cd mods && find . -name '*.ktx' > /tmp/ktx_list.txt
COPYFILE_DISABLE=1 tar -cf /tmp/ktx.tar -T /tmp/ktx_list.txt
adb push /tmp/ktx.tar /sdcard/ktx.tar
adb shell 'cd /sdcard/OpenMWMods && tar -xf /sdcard/ktx.tar && rm /sdcard/ktx.tar'
```

Verified result (Retroid Pocket 6, 7.36 GB): the full "Director's Cut" list
(Tamriel Rebuilt + Project Cyrodiil + Skyrim: HotN) runs at ~1.5-1.8 GB peak RSS
with ~2.4 GB free — where it previously OOM-killed at ~7 GB. Re-run the
converter whenever you install or update mods that add `.dds` files.
