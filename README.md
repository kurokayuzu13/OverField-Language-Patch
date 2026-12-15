# OverField Japanese Patch v0.2

Native Japanese localization for the Chinese Windows client of **OverField**. The patch overwrites Japanese content directly into the game's YooAsset bundle files; it does not require XUnity, BepInEx, or a translation overlay.

## What changed in v0.2

- **In-place install.** Bundle file contents are overwritten at the paths the game's own manifest already points to. The manifest, its `.hash` and the version pointer are **never modified**, so the launcher's resource verification always sees the original triplet and can never fail with "failed to update the resource manifest".
- **The original bundle files are backed up first.** Every file the patch overwrites (and its cache `__info`) is copied to `PatchBackups\unmodified` with a SHA-256 in `state.json`, so `--restore` can put the original Chinese client back. The manifest is not touched either way.
- 14 bundle files: 13 localized UI/scene bundles plus a rebuilt `pbstaticconfigure` text bundle whose entry framing is preserved from the original file (only text values change; all protobuf lengths are recomputed, entry order and ids stay those of the original).

## What is included

- The complete v0.2 patch set: 14 bundle files (13 localized bundles + `pbstaticconfigure`).
- Official Japanese donor text where a matching Chinese source was verified, with curated fallback text for content without a matching donor.
- A standard-library Python installer with game-root validation, read-only checks by default, and guarded in-place writes.

"Complete patch set" means all 14 bundles in this release, **not verified 100% Japanese coverage of the entire game**. Some names still use different attested donor variants in different contexts, and every runtime screen has not been exhaustively audited.

## Compatibility

| Requirement | Supported value |
| --- | --- |
| Platform | Windows PC |
| Client | Chinese client, program build `2026-10-21-14-05-50` used for this patch |
| Active YooAsset revision | `2026-11-25-19-54-41` or `2026-12-04-03-00-00` |
| Manifest format | YooAsset `2.0.0` |
| Installer | Python 3.10 or newer; no third-party packages |

The installer validates the game root before reading anything: `launcher.exe`, `launcher_Data\data.unity3d` and the manifest version pointer must exist, otherwise it refuses with `Not an OverField game root`. No Android client is supported by this release.

## Check what is installed

    python install.py --game "C:\path	o\OverField" --check

Read-only: it never queries the server and never writes a file. Add `--human` for the column summary. The in-place mode reports how many of the 14 files still need overwriting. `--check` and `--apply` both leave the manifest untouched.

## Install

No Python knowledge needed. Extract the patch anywhere (outside the game directory is safest), then:

**Easiest - install.cmd:**

1. Close OverField completely.
2. Run `install.cmd` in the extracted folder.
3. Type the full path to your OverField folder (the one containing `launcher.exe`), or drag that folder onto `install.cmd`.
4. It runs the read-only check first, then offers menu 1 (install), 2 (restore), 3 (quit). Menu 2 copies the backed-up originals back over the patched bundles.

The game folder can be anywhere - Steam (`D:\SteamLibrary\steamapps\common\OverField`), a standalone install, or any custom location. The installer never assumes a Steam path.

**Manual - terminal:**

1. Close OverField completely.
2. Check first, pointing `--game` at YOUR install root:

   ```powershell
   py -3 install.py --game "C:\Games\OverField" --check
   ```

3. Apply only after the check succeeds:

   ```powershell
   py -3 install.py --game "C:\Games\OverField" --apply
   ```

4. Start OverField and inspect the dialogue names and the main menu.

Do not copy a manifest from another installation or rename bundles manually. The installer writes only the 14 bundle files listed in `payload.json`, keeps every manifest record untouched, and leaves superseded bundles on disk.

## Verification and limits

Each payload bundle was checked against its SHA-256 in `payload.json` before writing. File consistency does not establish runtime coverage or visual fit. This is a **prerelease**, not a declaration that every translation or screen is finished.
