## v0.1.2-ko - Korean patch (translated from the Chinese source)

### Added
- Korean in-game text: 14 bundles rebuilt from the Chinese source strings, 1319 text fields replaced
  across the text tables, UI prefabs and scenes.
- Translation pipeline committed with the patch: `translation/tools/ko_translate.py` (single string) and
  `ko_translate_batch.py` (batched, same per-string validator), plus `ko_repack.py` and `ko_payload.py`.
- `install.cmd` launcher labelled for the Korean patch; run files are `.KoreanPatchInstaller.lock` and
  `KoreanPatchBackups/`.

### Installed-state report
- `--check` classifies each bundle against the payload target and a `known_records` map keyed by
  language, so it reports `english-patch-installed`, `japanese-patch-installed`,
  `korean-patch-installed`, `unmodified-chinese-client`, `unknown-patch` or `mixed`.
- The Korean payload lists the English and Japanese records, so it can replace either install directly.

### Included
- 14 bundles, verified per file: md5, sha256, crc32, size and YooAsset unity_crc recomputed and
  re-checked after repacking. Zero integrity failures.
- 40 installer unit tests pass.

### Compatibility
- Chinese Windows client: program build `2026-10-21-14-05-50`.
- Active YooAsset revision `2026-12-04-03-00-00`.
- Python 3.10+ (or use install.cmd); no external Python dependencies.

### Status
File-level validation passed for all 14 bundles. Korean rendering in game has not been verified.
Translation is automated from the Chinese source and is not an official Korean localization.
