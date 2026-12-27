---
name: openmw-android-memory-crash-diagnosis
description: Diagnose out-of-memory crashes, "device is not responding" lmkd kills, and memory-pressure issues in the OpenMW Android port. Use whenever the app crashes or its memory balloons on Android — fast-travel/cell-loading crashes, "it crashes after a while", any investigation into how much memory the game is using and why it was killed. Also use it to profile memory (PSS/RSS/swap, native heap vs GPU) before choosing a fix.
---

# OpenMW Android — memory crash diagnosis

## Overview

A repeatable method for measuring and diagnosing out-of-memory kills in the
OpenMW Android port. The crash you usually see is not a native segfault but the
Linux **low-memory killer (lmkd)** killing the foreground app because the device
is thrashing. This skill walks you through reproducing with live monitoring,
decoding the crash signature, and finding *where* the memory actually goes so
you can aim a fix instead of guessing.

## When to use

- The app closes during fast-travel, cell loading, or after a long play session.
- `logcat` shows `lowmemorykiller: Kill … reason: device is not responding`.
- You want to know whether a crash is memory-bound vs some other bug.

## Step 1 — Reproduce under live monitoring

Run `scripts/live_monitor.sh` before triggering the crash. It pins the app's pid
(so an auto-restart can't mask the crash), samples `dumpsys meminfo` at 1s, and
captures the crash trace on exit.

```bash
# start the monitor first (it waits for the app), then drive the game
scripts/live_monitor.sh /tmp/live.log 1800 1800
```

It records, per sample: `TOTAL PSS / RSS / SWAP PSS`, plus the full `dumpsys
meminfo` category table and `smaps_rollup` in a `.breakdown` sidecar file.

Key numbers to pull afterward:

```bash
grep -oE 'TOTAL PSS:[[:space:]]*[0-9]+' /tmp/live.log | grep -oE '[0-9]+' | sort -n | tail -1   # peak PSS (KB)
grep -oE 'TOTAL SWAP PSS:[[:space:]]*[0-9]+' /tmp/live.log | grep -oE '[0-9]+' | sort -n | tail -1 # peak swap
```

Note: the monitor's last valid sample can under-report the real peak, because the
app becomes unresponsive (`dumpsys meminfo` returns empty) right before the kill.
Trust the `lowmemorykiller: Kill … to free XkB rss, YkB swap` line in `logcat` for
the true kill-time numbers.

## Step 2 — Decode the crash signature

```text
lowmemorykiller: Kill 'is.xyz.omw_nightly_052.debug' (pid), oom_score_adj 0
  to free 850480kB rss, 1109608kB swap; reason: device is not responding
```

- `oom_score_adj 0` = the app was foreground and lmkd still killed it — the
  device was critically out of memory, not "the app was in the background".
- The thing that trips the kill is **zram thrashing**: watch the
  `thrashing: N% thrashing_limit: 30%` lines. Once `N%` is sustained near/over
  the limit, lmkd escalates. It is *not* a fixed swap ceiling — the same swap
  level can survive or crash depending on how fast memory is churning.

## Step 3 — Find where the memory goes

The single most informative view is the `dumpsys meminfo` **category table** at
the peak (see the `.breakdown` file). Read it as a split of three buckets:

| Bucket | What it is |
|---|---|
| **Native Heap** | C++ heap: meshes, osg scene graph, physics, ESM records, actors |
| **Graphics** (EGL+GL mtrack) | GPU textures/VBOs |
| **Unknown / mmaps** | driver allocations, `.so`/`.apk`/`.dex` mappings |

In the TR fast-travel case this immediately showed **Native Heap ≈ 86%, GPU ≈
7.5%** — i.e. the game was CPU-side mesh bound, not texture bound. Cross-check
with an ESM reference count (`scripts/count_refs.py`) to see *what kind* of
objects dominate a cell (statics vs NPCs vs containers). If statics dominate,
"reduce textures" and "lazy-load NPCs" are both wrong fixes.

**Rule:** before writing a fix, name the biggest bucket. Don't optimize what
you haven't measured.

## Step 4 — Cold load vs transition

The comparison that isolates the real problem:

- **Cold load** of the destination (fresh start, no travel): the steady-state cost.
- **Transition** into it: the steady-state *plus* the origin's lingering memory.

If the transition peaks well above the cold load, the excess is the **origin's
resources not being freed before the destination loads** — that's a *different*
bug than "the destination is too big". In the TR case the gap was ~0.7 GB of
swap, and it was caused by the next gotcha.

## The osg unref queue gotcha

When a cell is unloaded, its scene-graph nodes are **not destroyed
immediately** — they are pushed onto OpenMW's `SceneUtil::UnrefQueue` and
unreferenced asynchronously at end-of-frame (see `objects.cpp` →
`mUnrefQueue.push(...)` and `engine.cpp` → `mUnrefQueue->flush(...)`).

Consequence: any "return freed memory to the OS" call (e.g. `mallopt(M_PURGE)`)
placed right after an unload runs *before* those nodes are actually freed, so
the origin's memory is not handed back. To make it effective you must flush the
unref queue synchronously first (`UnrefQueue::flushAndWait`) and *then* purge.

## Reference numbers (TR fast-travel crash, Retroid Pocket 6: 7 GB RAM + 4 GB zram)

- Cold load of a dense 9-cell city: ~1.79 GB PSS / 0.55 GB swap — survives.
- Transition into it: ~2.15 GB PSS / 1.47 GB swap — crashes (thrashing).
- Dense city reference count: 1788 statics (67%) vs 60 actors (2.3%).
- Reduced (vanilla) mod list at max view distance 7168: peak 1.74 GB PSS /
  344 MB swap, steady ~886 MB — comfortably stable.

## Bundled scripts

- `scripts/live_monitor.sh` — pid-pinned `dumpsys meminfo`/`smaps`/logcat sampler.
  Package name and paths are hardcoded to the 0.52 nightly debug build; edit the
  `PKG`/`LOG`/`KGSL` vars at the top for a different build.
- `scripts/count_refs.py` — counts CELL references by type (statics/NPCs/etc.)
  across ESM files, to see what dominates a cell.
