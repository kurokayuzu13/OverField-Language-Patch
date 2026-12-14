## v0.1.2-ja - Japanese patch (translated from the Chinese source)

### Added
- Real Japanese in-game text: 14 bundles rebuilt from the Chinese source strings, 1070 text fields
  replaced across the text tables, UI prefabs and scenes.
- Translation pipeline committed with the patch: `translate_jp.py` (CN to JP with glossary) plus the
  per-string validator that rejects untranslated, assistant-style, tag-damaged or line-break-mismatched output.
- `install.cmd` launcher labelled for the Japanese patch; run files are `.JapanesePatchInstaller.lock`
  and `JapanesePatchBackups/`.

### Changed from the English release
- Every bundle is repacked from the Chinese source, not from the English patch, so Japanese is the
  authoritative text layer in this payload.
- Multiline fields keep the original CRLF line endings of each text field.
- Placeholder and identifier strings, numbers, symbols and the two Japanese legal notices are carried
  over unchanged.

### Included
- 14 bundles, verified per file: md5, sha256, crc32 and the YooAsset unity_crc of every target record
  were recomputed and re-checked after repacking. Zero integrity failures.
- Compatibility-checked installer with backups and guarded restoration (33 unit tests).

### Compatibility
- Chinese Windows client used for this patch: program build `2026-10-21-14-05-50`.
- Active YooAsset revision `2026-12-04-03-00-00`.
- Exact affected source/target bundle records are checked, not just the revision string.
- Python 3.10+ (or use install.cmd); no external Python dependencies.

### Installed-state report
- `--check` now classifies the current install per bundle: `unmodified-chinese-client`,
  `english-patch-installed`, `japanese-patch-installed`, `unknown-patch` or `mixed`, with counts and the
  names of unrecognised bundles. stdout stays valid JSON; the verdict line goes to stderr.
- Three tests cover the original, English and unknown report paths (38 unit tests total).

### Upgrading from the English patch
- Each payload entry carries `accepted_records` with the English release's bundle record, so the
  Japanese patch applies directly over an English-patched install. Unknown bundle states are refused.
- Two new installer tests cover the accept and refuse paths (35 unit tests total).

### Status
File-level validation passed for all 14 bundles. In-game rendering of the Japanese text, menu widths and
any remaining English strings have not been verified inside the running game. Translation is automated
from the Chinese source and is not an official Japanese localization.
