"""Regenerate reports/artifact-validation.json from the verified JP payload."""
import json
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'tools'))
import UnityPy

ROOT = Path(__file__).resolve().parent
JP = ROOT / 'JP'
payload = json.loads((JP / 'payload.json').read_text(encoding='utf-8'))
checks = []
for b in payload['bundles']:
    data = (JP / b['file']).read_bytes()
    env = UnityPy.load(data)
    unity = zlib.crc32(next(iter(env.file.files.values())).reader.bytes)
    del env
    checks.append({
        'name': b['target_record']['name'],
        'hash': b['target_record']['hash'],
        'size': len(data),
        'sha256': b['sha256'],
        'crc': b['target_record']['crc'],
        'unity_crc': b['target_record']['unity_crc'],
        'crc_verified': zlib.crc32(data).to_bytes(4, 'little').hex() == b['target_record']['crc'],
        'unity_crc_verified': unity == b['target_record']['unity_crc'],
    })
report = {
    'patch_version': payload['patch_version'],
    'revision': payload['revision'],
    'target_language': 'ja',
    'translation_source': 'Chinese (String_Simplified / in-game MonoBehaviour text fields)',
    'translation_method': 'automated CN->JP translation with glossary, validated per string',
    'runtime_verified': False,
    'bundle_checks': checks,
}
out = JP / 'reports' / 'artifact-validation.json'
out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
print('wrote', out, len(checks), 'bundle checks')
