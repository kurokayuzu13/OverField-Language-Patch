# OverField English Patch

Native English localization for the Chinese Windows client of **OverField**. The patch writes English directly into the game's YooAsset data; it does not require XUnity, BepInEx, or a translation overlay.

## What is included

- The complete **currently installed patch set**: 13 localized bundles, including native text tables, selected UI prefabs, and selected scenes.
- Official English donor text where a matching Chinese source was verified, with machine-translated or curated fallback text for content without a matching donor.
- Source-attributed character and NPC name corrections.
- Main-menu labels with bounded widths and explicit two-line labels.
- A standard-library Python installer with compatibility checks, manifest merging, backups, and guarded restoration.

“Complete patch set” means all 13 bundles in this release, **not verified 100% English coverage of the entire game**. Some names still use different attested donor variants in different contexts. Embedded dialogue assets, all places/items, and every runtime screen have not been exhaustively audited. The latest menu change has passed file-level validation but has not been visually verified in game.

## Compatibility

| Requirement | Supported value |
| --- | --- |
| Platform | Windows PC |
| Client | Chinese client, program build `2026-10-21-14-05-50` used for this patch |
| Active YooAsset revision | `2026-11-25-19-54-41` or `2026-12-04-03-00-00`, whichever the server reports |
| Manifest format | YooAsset `2.0.0` |
| Installer | Python 3.10 or newer; no third-party packages |

Revision equality alone is insufficient: the installer also requires each affected bundle record to match the original source or this release's target record. It refuses unrelated bundle versions. No Android or other client revision is supported by this release.

## Check what is installed

    python install.py --game "C:\path	o\OverField" --check

Read-only; prints a JSON report plus a one-line verdict:

| Verdict | Meaning |
| --- | --- |
| `unmodified-chinese-client` | no patch installed, all bundle records are original |
| `english-patch-installed` | this English patch is present |
| `japanese-patch-installed` | the Japanese patch is present; this patch can replace it directly |
| `korean-patch-installed` | the Korean patch is present; this patch can replace it directly |
| `unknown-patch` | bundle records match no known patch |
| `mixed` | some bundles patched, some still original |

Python is required. Install it from the Microsoft Store or another trusted source; the installer
looks for `py -3` or `python` and refuses to run without it.

## Resource version handling

Before anything is written, the installer asks the server which resource version is expected. If your
client sits on a different revision it switches the version pointer to the server revision, reusing a
manifest already on disk, restoring one from `PatchBackups/unmodified`, or downloading it from the
update host. It never moves the pointer downwards and never deletes caches, so a client already updated
past this patch keeps working. If the server cannot be reached the pointer is left untouched and the
patch proceeds against the active revision. Create a file named `.ofp-no-server-sync` next to
`install.py` to skip the query completely.

## Install

No Python knowledge needed. Download **OverField-English-Patch-v0.1.3.zip** from [Releases](https://github.com/kurokayuzu13/OverField-Language-Patch/releases), extract it anywhere (outside the game directory is safest), then:

**Easiest — install.cmd:**

1. Close OverField completely. If this is a fresh install, start and update the unmodified client once, then close it so the active downloaded manifest exists.
2. Run `install.cmd` in the extracted folder. It prompts for the game path.
3. Either type the full path to your OverField folder (the one containing `launcher.exe`) and press Enter, or drag that folder onto the `install.cmd` file itself and drop it.
4. It runs the compatibility check first; press `Y` to apply only when the check passes.

The game folder can be anywhere — Steam (`D:\SteamLibrary\steamapps\common\OverField`), a standalone install, or any custom location. The installer never assumes a Steam path.

**Manual — terminal (same installer, no .cmd):**

1. Close OverField completely.
2. Open a terminal in the extracted patch directory and check your installation, pointing `--game` at YOUR install root (the folder containing `launcher.exe`):

   ```powershell
   py -3 install.py --game "C:\Games\OverField" --check
   ```

   If `py` is not available, use `python` instead. The installer requires Python 3.10 or newer; no third-party packages.
3. Apply only after the compatibility check succeeds:

   ```powershell
   py -3 install.py --game "C:\Games\OverField" --apply
   ```

4. Start OverField and inspect the dialogue names and main menu.

Do not copy a manifest from another installation or rename bundles manually. The installer merges only the 14 affected records into your own manifest, keeps unrelated records unchanged, and leaves superseded bundles on disk. Backups are stored under the game's `PatchBackups/unmodified` directory. The installer does not close or launch the game.

## Restore

Close OverField and pass the backup directory printed by the installer:

```powershell
py -3 install.py --game "C:\Games\OverField" --restore "C:\Games\OverField\PatchBackups/unmodified\BACKUP_DIRECTORY"
```

Restoration refuses to overwrite a manifest that has changed since that installation. Game updates or manifest refreshes may select original Chinese bundles again; do not force this release onto a different revision.

## Verification and limits

The release payload was exported from the active installed manifest and each of its 14 bundles was checked for MD5, SHA-256, size, file CRC, and decompressed Unity CRC. Portable verification results are included under `reports/`. The local active cache also passed the 109-bundle consistency check.

File consistency does not establish runtime coverage or visual fit. This is a **prerelease**, not a declaration that every translation or screen is finished.
