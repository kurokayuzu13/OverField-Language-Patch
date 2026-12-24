# OverField Korean Patch v0.5

Native Korean localization for the Chinese Windows client of **OverField**. The patch
replaces bundle contents directly at the paths the game's YooAsset manifest already
points to; it does not need XUnity, BepInEx or a translation overlay.

## What changed in v0.5

- `payload.json` `patch_version` = `v0.5` with the 430 bundle payload, revision
  `2026-12-04-03-00-00`.
- Korean: `思源宋体-Heavy SDF` (path_id -7864031068147384616, 419 static chars, 0
  Hangul) and the per-bundle `LiberationSans SDF` in the menutask UI got a
  Hangul-capable fallback (`2_SourceHanSansSC-Medium SDF 1`, dynamic, all 11172
  Hangul syllables in the source TTF). 562 Korean labels that drew empty boxes now
  render real glyphs; audit over all bundles: 0 labels left without a usable glyph.
- `String/` holds the per-category translation JSON regenerated from the master sheet
  (48 tabs, 155637 rows); `sheet/OverField-Translation-Master.xlsx` is the master.
- Orphan bundle files that were no longer listed in `payload.json` removed from
  `bundles/`.

## Install in place

`install.py` overwrites bundle file contents where the active manifest already looks
for them (flat `StreamingAssets` first, then `CacheFiles` with a matching `__info`).
The manifest, its `.hash` and the version pointer are never modified, so the
launcher's resource verification always sees the original triplet.

Before the first overwrite every target file (and its cache `__info`) is copied to
`PatchBackups\unmodified` with a SHA-256 in `state.json`; `--restore` puts the
original Chinese client back.

## What is included

- 430 bundle files: `bundles/` in the package, listed in `payload.json` with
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
