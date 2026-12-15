## v0.1.3-en - server version alignment, no more rollback pointer

### Changed
- `install.cmd` / `install.py` now align the client with the resource version the
  server declares (asked through the dispatch endpoint). If the local pointer is
  on another revision, the matching manifest is reused from disk, restored from a
  backup, or downloaded from the update host - the pointer is never rewritten
  downwards, so a client already updated to a newer revision is left alone.
- The forced rollback to `2026-11-25-19-54-41` is gone; `SERVER_REVISION` is no
  longer used to move the pointer.
- Unmodified backups are written straight into `<Game>\PatchBackups\unmodified`
  (manifest `.bytes`, `.hash`, `.version`, `state.json`) so the restore step and
  install.cmd menu 2 always find them. Previous timestamped subfolders still restore.
- Set `SERVER_REVISION`-free opt-out: a `.ofp-no-server-sync` file next to
  `install.py` disables the version query for offline use.

### Fixed
- "gagal terhubung" / connection failure after a rollback: the client sat on
  `2026-11-25-19-54-41` while the server advertised `2026-12-04-03-00-00`, tried to
  fetch that manifest, and the host answered 404. The installer now puts the client
  on the revision the server wants, so no download is attempted at startup.
- Clients pushed to `2026-12-04-03-00-00` by the v0.1.1 / v0.1.2 packages can be
  re-patched in place: this release accepts both revisions and overlays the English
  records on top of the state it finds.

### Included
- 13 localized bundles (the identity-only `pbstaticconfigure` bundle is no longer
  shipped), verified per file: md5, sha256, crc32, size and YooAsset unity_crc.
- 1692 localized rows; automated scan finds no remaining Chinese text in the
  patched fields.

### Compatibility
- Chinese Windows client: program build `2026-10-21-14-05-50`.
- Active YooAsset revision: `2026-11-25-19-54-41` or `2026-12-04-03-00-00`.
- Python 3.10+ (or use install.cmd); no external Python dependencies.

### Status
File-level validation only (`--check` plus per-file integrity). In-game rendering
of this revision has not been visually verified.
