"""Copy repacked JP bundles into JP/bundles and recompute payload.json records.

For every payload entry the target bundle file is the repacked output for that
target hash. The 0fd9910f entry has no editable text table, so its verified
English build is carried over unchanged. Each target_record is recomputed:
  hash  = md5(bundle bytes)
  crc   = crc32(bundle bytes) as 4-byte little-endian hex
  size  = len(bundle bytes)
  unity_crc = crc32 of the first CAB file inside the bundle (YooAsset scheme)
and sha256 is refreshed. source_record (the CN original) is left untouched.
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
JP = ROOT / 'JP'
RP = JP / 'repacked'
EN = ROOT / 'EN' / 'bundles'
DEST = JP / 'bundles'


def unity_crc(data):
    env = UnityPy.load(data)
    value = zlib.crc32(next(iter(env.file.files.values())).reader.bytes)
    del env
    return value


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    payload = json.loads((JP / 'payload.json').read_text(encoding='utf-8'))
    for entry in payload['bundles']:
        target = entry['target_record']['hash']
        repacked = RP / (target + '.bundle')
        if repacked.is_file():
            source_file = repacked
        else:
            source_file = EN / (target + '.bundle')
        if not source_file.is_file():
            raise SystemExit('missing bundle for ' + target)
        data = source_file.read_bytes()
        new_hash = hashlib.md5(data).hexdigest()
        (DEST / (new_hash + '.bundle')).write_bytes(data)
        entry['target_record']['hash'] = new_hash
        entry['target_record']['crc'] = zlib.crc32(data).to_bytes(4, 'little').hex()
        entry['target_record']['size'] = len(data)
        entry['target_record']['unity_crc'] = unity_crc(data)
        entry['sha256'] = hashlib.sha256(data).hexdigest()
        entry['file'] = 'bundles/' + new_hash + '.bundle'
        print(entry['target_record']['name'][:50], new_hash[:8], len(data))
    (JP / 'payload.json').write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n',
                                     encoding='utf-8')
    print('payload.json updated for', len(payload['bundles']), 'bundles')


if __name__ == '__main__':
    main()
