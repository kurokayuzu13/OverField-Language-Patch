## v0.2-en - in-place install, manifest never touched

### Changed
- The installer now overwrites bundle file contents in place, at the paths
  the game's active manifest already points to (flat StreamingAssets first,
  then CacheFiles with a matching __info). `payload.json` carries
  `mode: inplace` with `name/file/sha256/size` per bundle.
- `--check` is a pure read in this mode: it validates the game root, the
  manifest triplet and per-file SHA-256, and never queries the server nor
  writes any file. The server version query now runs only on `--apply` /
  `--restore`.
- The installer refuses a placeholder folder early:
  `Not an OverField game root (missing launcher.exe) ...` when
  `launcher.exe`, `launcher_Data\data.unity3d` or the manifest pointer is
  absent.

### Fixed
- Failed manifest update at startup: the launcher discards a local 12-04
  triplet whose `.bytes` differ from what it expects, then tries to
  download it from the update host, which answers 404. Since v0.2 nothing in
  the manifest changes, so the triplet always stays the original one.
- pbstaticconfigure text bundle: rebuilt from the original file with entry
  order and ids preserved and every protobuf length recomputed. The result
  parses as standard protobuf and the recruit / gacha panel opens.

### Included
- 14 bundle files: 13 localized bundles + `pbstaticconfigure`.
- Backup of every overwritten bundle file (plus cache `__info`) in
  `PatchBackups\unmodified`, with SHA-256 per file in `state.json`.
  `--restore` copies them back; a corrupt backup is rejected, never applied.

### Compatibility
- Chinese Windows client, program build `2026-10-21-14-05-50`.
- Active YooAsset revision `2026-11-25-19-54-41` or `2026-12-04-03-00-00`.
- Python 3.10+ (or use install.cmd); no external Python dependencies.

### Status
File-level validation only (`--check` plus per-file SHA-256). In-game
rendering of this revision has not been visually verified.
