"""Retarget the patches at the shipped YooAsset revision 2026-11-25-19-54-41.

The previous payload was built against a runtime-downloaded 2026-12-04 manifest.
The manifests that actually ship with the client are
  2026-10-21-14-05-50 (buildin, StreamingAssets)
  2026-11-25-19-54-41 (launcher resource version)
and 13 of the 14 records are byte-identical between the 2026-12-04 payload and the
2026-11-25 manifest. Only pbstaticconfigure differs, and that bundle carries no text
(its record was an identity entry), so it is dropped instead of being rebuilt.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NEW_REVISION = '2026-11-25-19-54-41'
DIRS = {'en': ROOT / 'EN-release', 'ja': ROOT / 'JP', 'ko': ROOT / 'KO'}
DROP = 'assets_development_excel_scripts_pbstaticconfigure_resbundle_pbstaticconfigure.bundle'

for lang, directory in DIRS.items():
    payload_path = directory / 'payload.json'
    payload = json.loads(payload_path.read_text(encoding='utf-8'))
    before = len(payload['bundles'])
    payload['bundles'] = [b for b in payload['bundles']
                          if b['source_record']['name'] != DROP]
    payload['revision'] = NEW_REVISION
    payload_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'{lang}: revision -> {NEW_REVISION}, bundles {before} -> {len(payload["bundles"])}')

    installer = directory / 'install.py'
    text = installer.read_text(encoding='utf-8')
    old = "REVISION = '2026-12-04-03-00-00'"
    assert old in text, installer
    installer.write_text(text.replace(old, f"REVISION = '{NEW_REVISION}'"), encoding='utf-8')
    print(f'   install.py REVISION -> {NEW_REVISION}')

    for doc in ('README.md', 'INSTALL.txt'):
        path = directory / doc
        if path.is_file():
            body = path.read_text(encoding='utf-8')
            if '2026-12-04-03-00-00' in body:
                path.write_text(body.replace('2026-12-04-03-00-00', NEW_REVISION), encoding='utf-8')
                print(f'   {doc}: revision string updated')

# known_records must be regenerated for the remaining 13 entries
import subprocess
subprocess.run(['python', str(ROOT / 'make_cross_records.py')], check=True)