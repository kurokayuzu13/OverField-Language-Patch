## v0.1.2-en - installed-state report and Japanese-patch interoperability

### Added
- `--check` classifies the current install per bundle and reports a verdict:
  `unmodified-chinese-client`, `english-patch-installed`, `japanese-patch-installed`,
  `unknown-patch` or `mixed`, with per-bundle counts and the names of unrecognised bundles.
  stdout stays pure JSON; the verdict line goes to stderr.
- `accepted_records` in the payload: the English patch can be applied directly on top of an install
  carrying the Japanese patch (v0.1.2-ja), and the Japanese patch can replace an English install.

### Included (payload unchanged from v0.1.1)
- 14 localized bundles, verified per file: md5, sha256, crc32, size and YooAsset unity_crc.
- Native English text tables, UI prefab and scene text patches, name corrections.

### Compatibility
- Chinese Windows client: program build `2026-10-21-14-05-50`.
- Active YooAsset revision `2026-12-04-03-00-00`.
- Python 3.10+ (or use install.cmd); no external Python dependencies.

### Status
All 14 bundle records re-verified against the payload. In-game rendering is unchanged from v0.1.1.
