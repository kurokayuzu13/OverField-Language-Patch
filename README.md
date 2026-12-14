# OverField Japanese Patch

Japanese in-game text for the Chinese Windows client of **OverField**. The patch writes Japanese
directly into the game's YooAsset data; it does not require XUnity, BepInEx, or a translation overlay.

## What is included

- The complete patch set: 14 bundles, covering native text tables, selected UI prefabs, and selected scenes.
- Japanese text translated from the **Chinese source strings** (not from the English patch), with the
  project glossary applied to item, skill and system terms.
- Automated translation, validated per string: rich-text tags and literal backslash-n / backslash-t
  sequences must match the source, and no untranslated or assistant-style output is accepted into the payload.

"Complete patch set" means all 14 bundles in this release, **not verified 100% Japanese coverage of the
entire game**. Strings the Chinese client already stores as numbers, symbols, identifiers or existing
Japanese text are carried over unchanged. The patch has passed file-level integrity validation and has
not been verified inside the running game.

## Compatibility

| Requirement | Supported value |
| --- | --- |
| Platform | Windows PC |
| Client | Chinese client, program build `2026-10-21-14-05-50` used for this patch |
| Active YooAsset revision | `2026-12-04-03-00-00` |
| Manifest format | YooAsset `2.0.0` |
| Installer | Python 3.10 or newer; no third-party packages |

### Applying over the English patch

The payload lists the English release's bundle records as `accepted_records`, so this patch can be
applied directly on top of an install that already carries **OverField-English-Patch v0.1.x**. The
installer treats that state as a valid starting point and replaces it with the Japanese records.
Any other modified bundle state is still refused.

Revision equality alone is insufficient: the installer also requires each affected bundle record to
match the original source or this release's target record. It refuses unrelated bundle versions.

## Check what is installed

    python install.py --game "C:\path	o\OverField" --check

This is read-only and prints a JSON report plus a one-line verdict:

| Verdict | Meaning |
| --- | --- |
| `unmodified-chinese-client` | no patch installed, all bundle records are original |
| `english-patch-installed` | the English patch is present; this patch can replace it directly |
| `japanese-patch-installed` | this Japanese patch is already installed |
| `unknown-patch` | bundle records match neither the original client, the English patch, nor this patch |
| `mixed` | some bundles patched, some still original |

The report also carries per-bundle counts (`japanese`, `english`, `original`, `unknown`) and the names of
any unrecognised bundles. `install.cmd` runs the same check before it offers to apply.

## Install

No Python knowledge needed. Download **OverField-Japanese-Patch-v0.1.2.zip** from Releases, extract it
anywhere outside the game directory, then:

1. Close OverField.
2. Run `install.cmd` and drag the game folder (the one containing `launcher.exe`) onto it, or type the
   path when prompted.
3. Let it run the compatibility check, then confirm when it asks to apply.

Command-line equivalent:

    python install.py --game "C:\path	o\OverField" --check
    python install.py --game "C:\path	o\OverField" --apply

`--check` is read-only. Only `--apply` and `--restore` write game files.

## Files written to the game directory

- `.JapanesePatchInstaller.lock` - run state, removed on a clean finish.
- `JapanesePatchBackups/<timestamp>/` - originals of every replaced bundle record and the active
  manifest, used by `--restore`.

## Restore

    python install.py --game "C:\path	o\OverField" --restore

Restore refuses if the game changed unrelated files after the patch was applied.

## Notes

- Two longer customer-facing notices are already Japanese in the Chinese client; they are carried over as-is.
- Line breaks in multiline notices follow the original CRLF convention of each text field.
- Embedded dialogue assets outside these 14 bundles were not audited in this release.
