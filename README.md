# OverField Japanese Patch v0.5

Native Japanese localization for the Chinese Windows client of **OverField**. The patch
replaces bundle contents directly at the paths the game's YooAsset manifest already
points to; it does not need XUnity, BepInEx or a translation overlay.

## What changed in v0.5

- Version bump of all three packages to v0.5 with the 429 bundle payload.
- Korean package: the serif display font (`思源宋体-Heavy SDF`, 419 static chars, no
  Hangul) and the per-bundle `LiberationSans SDF` in the menutask UI now carry a
  Hangul-capable fallback, so 562 Korean labels stop rendering as empty boxes.
- Japanese package: the same fallback for the menutask `LiberationSans SDF` (7 kana
  labels).
- `String/` carries the per-category translation JSON regenerated from the master
  sheet (48 tabs, 155637 rows per language); `sheet/` carries the master workbook.
- Stale orphan bundle files dropped from the package folders; `payload.json`
  `patch_version` is `v0.5`.

## Install in place

`install.py` overwrites bundle file contents where the active manifest already looks
for them (flat `StreamingAssets` first, then `CacheFiles` with a matching `__info`).
The manifest, its `.hash` and the version pointer are never modified, so the
launcher's resource verification always sees the original triplet.

Before the first overwrite every target file (and its cache `__info`) is copied to
`PatchBackups\unmodified` with a SHA-256 in `state.json`; `--restore` puts the
original Chinese client back.

## What is included

- 429 bundle files: `bundles/` in the package, listed in `payload.json` with
  `name`, `file`, `sha256`, `size`.
- `install.py` (standard library only, Python 3.10+), `install.cmd`, `manifest.py`.
- `String/` translation JSON per sheet tab and `sheet/OverField-Translation-Master.xlsx`.

## Compatibility

| Requirement | Supported value |
| --- | --- |
| Platform | Windows PC |
| Client | Chinese client, program build `2026-10-21-14-05-50` |
| Active YooAsset revision | `2026-12-04-03-00-00` (or the earlier 2026-11-25 revision) |
| Manifest format | YooAsset `2.0.0` |
| Installer | Python 3.10 or newer, no third-party packages |

## Check and install

    python install.py --game "C:\path\to\OverField" --check
    python install.py --game "C:\path\to\OverField" --human --check

Read-only: `--check` never writes a file. `--apply` performs the guarded in-place
write, `--restore <backup dir>` puts the originals back.

`install.cmd` wraps the same flow: close OverField, drag the game folder onto
`install.cmd`, then pick menu 1 (install), 2 (restore) or 3 (quit).
