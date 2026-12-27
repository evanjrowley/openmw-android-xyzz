---
name: openmw-android-port-patch-cycle
description: Iterate on the OpenMW Android port fork (openmw-android-xyzz) — draft a source patch, push it to CI, install the built APK, and test it on the device. Use for any "add/fix a patch and get it running on the Retroid" request, when applying or reordering the port's patch series, or when a new setting needs a rebuilt defaults.bin. Also covers the Android-API/bionic gotchas (mallopt, M_PURGE) and the version-stamp/defaults.bin staleness trap.
---

# OpenMW Android — port patch cycle

## Overview

The loop for changing the OpenMW Android port: write a patch into
`buildscripts/patches/openmw-0.52/`, let CI cross-compile it, install the APK,
and verify on the device. Two hard-won gotchas (the `defaults.bin`/version-stamp
trap, and the `ANDROID_API=21` bionic API guards) will silently waste a full
cycle if you don't know them, so read the `references/defaults-bin-mechanics.md`
notes before touching settings.

## Patch format and conventions

Patches live in `buildscripts/patches/openmw-0.52/*.patch`, numbered `00NN-...`,
applied in filename order by `buildscripts/build-openmw.sh` with `git apply`.
They are idempotent: the script checks `git apply --check`, then `-R --check`.

Structure of a patch file (mailbox header + body + diff):

```
From 0000000000000000000000000000000000000000 Mon Sep 17 00:00:00 2001
From: ZCode <zcode@localhost>
Date: Fri, 25 Dec 2026 00:00:00 -0500
Subject: [PATCH] Android: <one-line summary> (<NNNN>)

<body explaining why, not just what>

---
diff --git a/... b/...
```

To author a patch against the checkout at `~/Projects/openmw-0.52`
(tag `openmw-52-rc4`):

1. Reset to the tag and apply all existing patches in order.
2. Commit them as a "wip base", make your new edits, and `git diff` gives you
   only the new patch's changes.
3. Verify the full series still applies: reset → `git apply` 0001..NNNN.

## Build / CI loop

```bash
git add buildscripts/patches/openmw-0.52/NNNN-....patch
git commit -m "0.52: <summary> (NNNN)"
git push origin openmw-0.52
gh run list --branch openmw-0.52 --limit 1      # find the run id
gh run watch <run-id> --exit-status --interval 30
```

CI cross-builds the whole thing in ~6 min. A failed run means a compile/link
error in your patch — pull it with `gh run view <id> --log-failed`.

## Install / test loop

```bash
gh run download <run-id> -n omw-debug-arm64-v8a -D /tmp/artifact
adb install -r /tmp/artifact/omw_debug_0.52.0-51.apk
adb shell am force-stop is.xyz.omw_nightly_052.debug
# then launch, and monitor with the memory-crash-diagnosis skill's live_monitor.sh
```

## The gotchas

**1. `defaults.bin` / version-stamp staleness.** The app only reinstalls static
files (including `defaults.bin`) when `BuildConfig.VERSION_CODE` changes. If you
add a *setting* (e.g. in `cells.hpp` + `settings-default.cfg`) without bumping
the version code, the on-device `defaults.bin` stays stale and the engine throws
"non-existing setting" or "default setting … is not initialized" at startup.
The `defaults.bin` is Base64-encoded settings text under
`/data/data/<pkg>/files/config/`. See
`references/defaults-bin-mechanics.md` for the exact fix (delete the version
stamp, or hand-edit the Base64).

**2. `ANDROID_API=21` bionic API guards.** The native build targets API 21
(`buildscripts/include/version.sh`), but some bionic symbols only exist at higher
API levels — e.g. `mallopt` is API 26+, `M_PURGE` is API 28+. A direct call
fails both compile ("undeclared identifier") and, if you hand-declare it, link
("undefined symbol"). Resolve the symbol at runtime with `dlsym`:

```cpp
#include <dlfcn.h>
if (void* sym = dlsym(RTLD_DEFAULT, "mallopt"))
    reinterpret_cast<int (*)(int, int)>(sym)(-101 /* M_PURGE */, 0);
```

**3. External vs internal `openmw.cfg`.** The engine reads both. The app
regenerates the *internal* one (`/data/data/<pkg>/files/config/openmw.cfg`,
base game only) each launch; the *external* one
(`/sdcard/omw_nightly_052/config/openmw.cfg`) holds the mod `data=`/`content=`
entries and is the thing to edit for mod changes (see the mod-list skill).
