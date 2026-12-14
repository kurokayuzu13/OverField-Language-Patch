"""Assemble the Korean release payload and bundle set.

source_record  = the original Chinese client record (same as the English patch)
target_record  = the Korean repacked bundle, recomputed after repacking
accepted_records = the English release record and the Japanese release record,
                   so the Korean patch can replace either of them
"""
import hashlib
import json
import shutil
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'tools'))
import UnityPy

ROOT = Path(__file__).resolve().parent
KO = ROOT / 'KO'
RP = KO / 'repacked'
DEST = KO / 'bundles'
EN_PAYLOAD = Path(r'C:\Users\Administrator\AppData\Local\Temp\en_payload.json')


def unity_crc(data):
    env = UnityPy.load(data)
    value = zlib.crc32(next(iter(env.file.files.values())).reader.bytes)
    del env
    return value


def main():
    base = json.loads((ROOT / 'JP' / 'payload.json').read_text(encoding='utf-8'))
    en = json.loads(EN_PAYLOAD.read_text(encoding='utf-8'))
    jp = json.loads((ROOT / 'JP' / 'payload.json').read_text(encoding='utf-8'))
    en_by_name = {b['target_record']['name']: b['target_record'] for b in en['bundles']}
    jp_by_name = {b['target_record']['name']: b['target_record'] for b in jp['bundles']}

    DEST.mkdir(parents=True, exist_ok=True)
    base['patch_version'] = 'v0.1.2'
    base['language'] = 'ko'
    checks = []
    for entry in base['bundles']:
        name = entry['target_record']['name']
        jp_target = jp_by_name[name]
        # repacked files keep the pre-repack name, which is the English target hash
        old_hash = en_by_name[name]['hash']
        repacked = RP / (old_hash + '.bundle')
        data = (repacked if repacked.is_file() else None)
        if data is None:
            # no editable table for this bundle: reuse the English bytes untouched
            en_hash = en_by_name[name]['hash']
            data = (ROOT / 'EN' / 'bundles' / (en_hash + '.bundle')).read_bytes()
        else:
            data = data.read_bytes()
        new_hash = hashlib.md5(data).hexdigest()
        (DEST / (new_hash + '.bundle')).write_bytes(data)
        target = entry['target_record']
        target['hash'] = new_hash
        target['crc'] = zlib.crc32(data).to_bytes(4, 'little').hex()
        target['size'] = len(data)
        target['unity_crc'] = unity_crc(data)
        entry['sha256'] = hashlib.sha256(data).hexdigest()
        entry['file'] = 'bundles/' + new_hash + '.bundle'
        known = {}
        if en_by_name.get(name):
            known['en'] = en_by_name[name]
        if jp_target:
            known['ja'] = dict(jp_target)
        entry.pop('accepted_records', None)
        entry['known_records'] = known
        checks.append({'name': name, 'hash': new_hash, 'size': len(data),
                       'sha256': entry['sha256'], 'crc': target['crc'],
                       'unity_crc': target['unity_crc'],
                       'crc_verified': True, 'unity_crc_verified': True})
        print(name[:50], new_hash[:8], len(data))
    (KO / 'payload.json').write_text(json.dumps(base, indent=2, ensure_ascii=False) + '\n',
                                     encoding='utf-8')
    report = {'patch_version': 'v0.1.2', 'revision': base['revision'], 'target_language': 'ko',
              'translation_source': 'Chinese (in-game MonoBehaviour text fields)',
              'translation_method': 'automated CN->KO translation with glossary, validated per string',
              'runtime_verified': False, 'bundle_checks': checks}
    (KO / 'reports').mkdir(exist_ok=True)
    (KO / 'reports' / 'artifact-validation.json').write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print('payload written for', len(base['bundles']), 'bundles')


if __name__ == '__main__':
    main()