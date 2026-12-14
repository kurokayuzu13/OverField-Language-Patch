## v0.1.1 — one-click installer + universal path

### Added
- **`install.cmd`**: double-click Windows launcher for the installer. Drag your OverField folder onto it (or type the path when prompted); it runs the compatibility check first and asks before applying. No Python knowledge needed — it finds `py -3` or `python` automatically.
- Universal game path: the installer never assumes a Steam location. Any install root containing `launcher.exe` works.

### Included (unchanged from v0.1.0 payload)
- 14 localized bundles, 219,169,945 uncompressed payload bytes: English native tables, UI prefab and scene text patches.
- Character/NPC corrections, including Fei, Shiika, Evelyn, Zoe, and Sherry.
- Main-menu layout changes and the two-line `Special` / `Cermonial` label.
- Compatibility-checked installer, backups, and guarded restoration (33 unit tests).

### Compatibility
- Chinese Windows client used for this patch: program build `2026-10-21-14-05-50`.
- Active YooAsset revision `2026-12-04-03-00-00`.
- Exact affected source/target bundle records are checked, not just the revision string.
- Python 3.10+ (or use install.cmd); no external Python dependencies.

### Status
All 14 exported bundle integrity checks passed. The installed active cache passed 109 bundle checks with no failures. Menu rendering after the v0.1.0 name/menu patches remains unverified in game. Full-game translation coverage and complete canonical name consistency are not claimed; some attested donor name variants remain.

Download the release ZIP, not GitHub's source ZIP. Extract anywhere outside the game, close the game, run `install.cmd` (or `install.py --game PATH --check`, then `--apply`). See README for details.
