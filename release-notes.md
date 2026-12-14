## Native English patch — initial prerelease

This release packages the complete currently installed localization set: **14 bundles, 219,169,945 uncompressed payload bytes**.

### Included
- English native data tables using verified official donor matches and fallback translations.
- Character/NPC corrections, including Fei, Shiika, Evelyn, Zoe, and Sherry.
- Selected UI and scene text patches.
- Main-menu layout changes and the two-line `Special` / `Cermonial` label.
- Compatibility-checked installer, backups, and guarded restoration.

### Compatibility
- Chinese Windows client used for this patch: program build `2026-10-21-14-05-50`.
- Active YooAsset revision `2026-12-04-03-00-00`.
- Exact affected source/target bundle records are checked, not just the revision string.
- Python 3.10+; no external Python dependencies.

### Status
All 14 exported bundle integrity checks passed. The installed active cache passed 109 bundle checks with no failures. Latest menu rendering remains unverified after installation. Full-game translation coverage and complete canonical name consistency are not claimed; some attested donor name variants remain.

Download the release ZIP, not GitHub's source ZIP. Extract outside the game, close the game, run `install.py --game PATH --check`, then `--apply`. See README for details.
