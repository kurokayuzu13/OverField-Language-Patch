"""Repack KO text tables onto the CN source bundles (Korean patch).

Key numbering matches tools/export_text.py. Mapping: KO/editable/<target>.json
names the target bundle; the CN counterpart comes from the KO payload's
source_record hash. Output: KO/repacked/<target>.bundle.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools'))
import UnityPy
from fields import FIELDS

ROOT = Path(__file__).resolve().parent
ED = ROOT / 'KO' / 'editable'
OUT = ROOT / 'KO' / 'repacked'
SRC = ROOT / 'CN' / 'bundles'


def load_tsv(path):
    edits = {}
    for line in path.read_text(encoding='utf-8').splitlines()[1:]:
        parts = line.split('\t', 3)
        if len(parts) != 4:
            continue
        edits[parts[0]] = parts[3].replace('\\n', '\n').replace('\\t', '\t')
    return edits


def match_line_endings(source_value, text):
    if '\r\n' in source_value and '\r' not in text:
        return text.replace('\n', '\r\n')
    return text


def bundle_rows(env):
    rows = []
    for obj in env.objects:
        if obj.type.name != 'MonoBehaviour':
            continue
        data = obj.read()
        attrs = vars(data)
        for field in sorted(FIELDS):
            value = attrs.get(field)
            if isinstance(value, str) and value.strip():
                rows.append((obj.path_id, field, obj, data, value))
    rows.sort(key=lambda r: (r[0], r[1]))
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    payload = json.loads((ROOT / 'KO' / 'payload.json').read_text(encoding='utf-8'))
    by_name = {b['target_record']['name']: b for b in payload['bundles']}
    # editable table names carry the pre-repack bundle file names, which are the
    # English release's target hashes; map those to the logical bundle name first.
    en = json.loads(Path(os.environ['TMPDIR'], 'en_payload.json').read_text(encoding='utf-8'))
    name_by_old_hash = {b['target_record']['hash']: b['target_record']['name'] for b in en['bundles']}
    written = 0
    total = 0
    for tsv in sorted(ED.glob('*.tsv')):
        meta = json.loads((ED / (tsv.stem + '.json')).read_text(encoding='utf-8'))
        target_name = meta['bundle']
        logical = name_by_old_hash.get(target_name.split('.')[0], target_name)
        entry = by_name.get(logical)
        if not entry:
            print('SKIP no payload entry', target_name)
            continue
        source = SRC / (entry['source_record']['hash'] + '.bundle')
        if not source.is_file():
            print('SKIP missing CN source', source.name)
            continue
        edits = load_tsv(tsv)
        env = UnityPy.load(str(source))
        changed = 0
        dirty = []
        seen = set()
        for n, (path_id, field, obj, data, value) in enumerate(bundle_rows(env)):
            key = f'{path_id}:{field}:{n}'
            seen.add(key)
            text = edits.get(key)
            if text is None or text == value:
                continue
            setattr(data, field, match_line_endings(value, text))
            dirty.append(data)
            changed += 1
        unmatched = set(edits) - seen
        if unmatched:
            print('WARN unmatched', len(unmatched))
        if changed:
            for data in dirty:
                data.save()
            raw = env.file.save(packer='lz4')
            raw = raw if isinstance(raw, bytes) else raw.encode('utf-8')
            (OUT / target_name).write_bytes(raw)
            written += 1
            total += changed
            print('WROTE', target_name, 'changed', changed, 'bytes', len(raw))
        else:
            print('UNCHANGED', target_name)
    print('BUNDLES_WRITTEN', written, 'FIELDS_CHANGED', total)


if __name__ == '__main__':
    main()