#!/bin/bash
# Live monitor + memory-breakdown profiler.
# Waits for the app, then samples the total PSS/RSS/swap timeline (1s) while also
# snapshotting the full `dumpsys meminfo` category table and /proc/<pid>/smaps_rollup
# so we can see WHERE the memory goes (Native Heap vs Graphics/Unknown vs anon vs
# file-backed) at the peak. Pins the launch pid so an app auto-restart can't mask a crash.
set -u
PKG="is.xyz.omw_nightly_052.debug"
LOG="/sdcard/omw_nightly_052/config/openmw.log"
KGSL="/sys/class/kgsl/kgsl-3d0"
OUT="${1:-$HOME/omw-modlist/out/live_manual.log}"
BREAKDOWN="${OUT}.breakdown"
MAX_SECS="${2:-1500}"
WAIT_TIMEOUT="${3:-900}"

echo "=== live monitor started $(date '+%H:%M:%S') ===" > "$OUT"
echo "waiting for $PKG to launch (timeout ${WAIT_TIMEOUT}s)" >> "$OUT"
: > "$BREAKDOWN"

adb logcat -c 2>/dev/null

# Phase 1: wait for the app process
PID=""
for _ in $(seq 1 $((WAIT_TIMEOUT / 2))); do
    PID=$(adb shell "pidof $PKG" 2>/dev/null | tr -d '\r')
    [ -n "$PID" ] && break
    sleep 2
done
if [ -z "$PID" ]; then
    echo "[$(date '+%H:%M:%S')] *** app never launched ***" >> "$OUT"
    echo "=== monitor aborted ===" >> "$OUT"
    exit 0
fi
echo "[$(date '+%H:%M:%S')] app launched pid=$PID" >> "$OUT"
LAUNCH_PID=$PID

START=$(date +%s)
PEAK_PSS=0; PEAK_SWAP=0; PEAK_RSS=0

while true; do
    NOW=$(date +%s)
    if ! adb shell "ps -p $LAUNCH_PID -o PID= 2>/dev/null" 2>/dev/null | grep -q .; then
        echo "[$(date '+%H:%M:%S')] *** PROCESS GONE (pid $LAUNCH_PID) after $((NOW-START))s (crash?) ***" >> "$OUT"
        break
    fi
    if [ $((NOW-START)) -ge "$MAX_SECS" ]; then
        echo "[$(date '+%H:%M:%S')] *** TIMEOUT ${MAX_SECS}s (still alive) ***" >> "$OUT"
        break
    fi
    TS=$(date '+%H:%M:%S')

    # Full dumpsys meminfo: save category table for breakdown + extract totals.
    DM=$(adb shell "dumpsys meminfo $LAUNCH_PID 2>/dev/null" | tr -d '\r')
    {
        echo "===== $TS pid=$LAUNCH_PID ====="
        echo "$DM" | grep -E "Native Heap|Dalvik Heap|Stack|Ashmem|Graphics|GL mtrack|Other dev|\.so mmap|\.apk mmap|\.dex mmap|\.oat mmap|\.art mmap|Other mmap|Unknown|TOTAL" 
        echo "--- smaps_rollup ---"
        adb shell "cat /proc/$LAUNCH_PID/smaps_rollup 2>/dev/null" | tr -d '\r'
    } >> "$BREAKDOWN"

    TOT=$(echo "$DM" | grep -E 'TOTAL (PSS|RSS|SWAP PSS)' | sed 's/^ *//' | tr '\n' ' ')
    PSS=$(echo "$TOT" | grep -oE 'TOTAL PSS:[[:space:]]*[0-9]+' | grep -oE '[0-9]+')
    RSS=$(echo "$TOT" | grep -oE 'TOTAL RSS:[[:space:]]*[0-9]+' | grep -oE '[0-9]+')
    SWAP=$(echo "$TOT" | grep -oE 'TOTAL SWAP PSS:[[:space:]]*[0-9]+' | grep -oE '[0-9]+')
    [ -n "$PSS" ] && [ "$PSS" -gt "$PEAK_PSS" ] && PEAK_PSS=$PSS
    [ -n "$RSS" ] && [ "$RSS" -gt "$PEAK_RSS" ] && PEAK_RSS=$RSS
    [ -n "$SWAP" ] && [ "$SWAP" -gt "$PEAK_SWAP" ] && PEAK_SWAP=$SWAP

    GPU_BUSY=$(adb shell "cat $KGSL/gpu_busy_percentage 2>/dev/null" | tr -d '\r')
    GPU_CLK=$(adb shell "cat $KGSL/clock_mhz 2>/dev/null" | tr -d '\r')
    CELL=$(adb shell "grep -E 'Loading cell|Unloading cell' $LOG 2>/dev/null | tail -1" | tr -d '\r')
    echo "[$TS] pid=$LAUNCH_PID | $TOT | GPU=$GPU_BUSY @ ${GPU_CLK}MHz | $CELL" >> "$OUT"
    sleep 1
done

echo "--- PEAK ---" >> "$OUT"
echo "peak PSS: $((PEAK_PSS/1024)) MB   peak RSS: $((PEAK_RSS/1024)) MB   peak SWAP PSS: $((PEAK_SWAP/1024)) MB" >> "$OUT"

echo "--- CRASH TRACE (logcat) ---" >> "$OUT"
adb logcat -d 2>/dev/null | grep -iE "lowmemorykiller: Kill|device is not responding|Fatal signal|SIGSEGV|SIGABRT|has died|Watchdog|am_kill|lmkd" | tail -30 >> "$OUT"

echo "--- kgsl OOM (dmesg) ---" >> "$OUT"
adb shell "dmesg 2>/dev/null | grep -iE 'kgsl.*out of memory' | tail -10" >> "$OUT"

echo "--- LAST openmw.log ---" >> "$OUT"
adb shell "tail -20 $LOG 2>/dev/null" >> "$OUT"

echo "=== monitor done $(date '+%H:%M:%S') ===" >> "$OUT"
echo "PEAK: PSS $((PEAK_PSS/1024)) MB, RSS $((PEAK_RSS/1024)) MB, SWAP $((PEAK_SWAP/1024)) MB"
