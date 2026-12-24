## v0.5 - Japanese package

### Changed
- `payload.json` `patch_version` = `v0.5`, 429 bundles, revision 2026-12-04-03-00-00.
- `String/` regenerated from the master sheet (48 tabs, 155637 rows): every row carries
  `key`, `bundle`, `cn`, `text`. `sheet/OverField-Translation-Master.xlsx` is the master.
- `README.md`, `INSTALL.txt`, `install.cmd` and the status note renamed/texted to v0.5.
- Orphan bundle files that were no longer in `payload.json` removed from `bundles/`.

### Fixed (font chain)
- Korean: `思源宋体-Heavy SDF` (path_id -7864031068147384616) had a fallback chain with
  no Hangul glyphs, and `LiberationSans SDF` in `ui_root_menutask` had no fallback at
  all. Both now list `2_SourceHanSansSC-Medium SDF 1` (dynamic, source TTF carries all
  11172 Hangul syllables) as a fallback. Audit across all 429 bundles: 0 Hangul labels
  left without a usable glyph.
- Japanese: the menutask `LiberationSans SDF` got the same fallback for 7 kana labels.

### Compatibility
- Chinese Windows client, program build `2026-10-21-14-05-50`.
- Active YooAsset revision 2026-12-04-03-00-00.
- Python 3.10+ or `install.cmd`; no external Python dependencies.
