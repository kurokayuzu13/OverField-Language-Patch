"""Rewrite known_records in every payload so each patch recognises the other two.

Each release payload lists, per bundle, the target records of the other languages.
Without this a patch refuses to overwrite a different patch with
'Incompatible full source record'.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIRS = {'en': ROOT / 'EN-release', 'ja': ROOT / 'JP', 'ko': ROOT / 'KO'}

payloads = {lang: json.loads((d / 'payload.json').read_text(encoding='utf-8'))
            for lang, d in DIRS.items()}

by_name = {lang: {b['source_record']['name']: b['target_record'] for b in p['bundles']}
           for lang, p in payloads.items()}

for lang, path in DIRS.items():
    payload = payloads[lang]
    for entry in payload['bundles']:
        name = entry['source_record']['name']
        known = {other: by_name[other][name]
                 for other in DIRS if other != lang and name in by_name[other]}
        entry['known_records'] = known
        entry.pop('accepted_records', None)
    (path / 'payload.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(lang, 'known_records per bundle:', sorted(next(iter(payload['bundles']))['known_records']))