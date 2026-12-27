# defaults.bin / version-stamp mechanics

The OpenMW Android app installs its *static* files (the Base64-encoded
`defaults.bin`, `openmw.base.cfg`, `gamecontrollerdb.txt`, and the engine
resources) into the app's private `files/config/` directory. It only re-runs
that install when the **version code** changes, so editing `settings-default.cfg`
(or adding a new `SettingValue` in `components/settings/categories/*.hpp`)
does **not** reach an already-installed device until either the version code is
bumped or you force a reinstall.

## Where things live

```
/data/data/<pkg>/files/
├── stamp                       # text file containing the last-installed VERSION_CODE
├── config/
│   ├── defaults.bin            # Base64-encoded settings text (the packed settings-default.cfg + Android tweaks)
│   ├── openmw.base.cfg
│   └── openmw.cfg              # regenerated each launch (base game only)
└── resources/
```

## Why a new setting breaks startup

OpenMW's `Settings::StaticValues::initDefaults()` constructs every `SettingValue`
and reads its value from `defaults.bin` *before* the user `settings.cfg` is
loaded. So:

- If a **declared** setting is **missing** from `defaults.bin` → the app throws
  `Trying to retrieve a non-existing setting: [Cells] …` and quits with a
  "Fatal error" dialog (the reverse of the next case).
- If a setting is **in** `defaults.bin` but **no longer declared** → it throws
  `Default setting [Cells] … is not initialized`.

Both are symptoms of `defaults.bin` being out of sync with the C++ `SettingValue`
declarations — i.e. a stale install, not a logic bug.

## Fixes

**Option A — force the reinstall (cleanest for a real version bump).**
Delete the version stamp; the app reinstalls static files on next launch:

```bash
adb shell run-as <pkg> rm -f files/stamp
```

Note: this also re-copies the engine resources, which is slow on first launch.
You can avoid that by writing the stamp back to the current version code after
manually fixing `defaults.bin` (Option B).

**Option B — hand-edit `defaults.bin` (fast, targeted).**
`defaults.bin` is just Base64-encoded settings text:

```bash
# pull + decode
adb shell run-as <pkg> cat files/config/defaults.bin | tr -d '\r' > /tmp/defaults.b64
base64 -d /tmp/defaults.b64 > /tmp/defaults.txt
# add/remove the line (e.g. "exterior cell load diagonals = true" under [Cells])
# ... edit /tmp/defaults.txt ...
# re-encode + push back
base64 -i /tmp/defaults.txt | tr -d '\n' > /tmp/defaults.new.b64   # macOS base64; no line wraps
adb push /tmp/defaults.new.b64 /sdcard/omw_nightly_052/defaults_new.bin
adb shell run-as <pkg> cp /sdcard/omw_nightly_052/defaults_new.bin files/config/defaults.bin
adb shell rm -f /sdcard/omw_nightly_052/defaults_new.bin
# then set the stamp to the current version code so the app skips the slow reinstall
adb shell run-as <pkg> sh -c 'echo 51 > files/stamp'   # 51 = the build's versionCode
```

Watch out: `wc -l` on the decoded text can report `0` for a single-line blob —
check the byte count instead.

## Key facts

- The app's version code is in `BuildConfig.VERSION_CODE`; the native build's
  min SDK (`ANDROID_API=21`) is a separate thing (`buildscripts/include/version.sh`).
- `settings-default.cfg` (the repo file) is packed into `defaults.bin` at build
  time by `pack_resource_file`. The device's `defaults.bin` is what the engine
  actually reads at runtime.
- The user's `settings.cfg` (`/sdcard/omw_nightly_052/config/settings.cfg`) is a
  *separate* override file and is **not** the same as `defaults.bin` — user
  overrides load after the defaults, so a setting that exists in `settings.cfg`
  does not rescue a stale `defaults.bin` (the startup crash happens before user
  overrides are applied).
