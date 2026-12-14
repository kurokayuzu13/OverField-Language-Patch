"""Repack JP text tables onto the CN source bundles.

Mapping: each JP editable json names the target bundle file (the hash the
game resolves), and the matching CN source bundle carries the original
bytes. The repacker loads the CN bundle, applies JP row edits by key, and
saves to JP/repacked/<target-name>.bundle with lz4 packer (same as the
proven English pipeline).
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tools'))
import UnityPy
from fields import FIELDS

ROOT = Path(__file__).resolve().parent
ED = ROOT / 'JP' / 'editable'
OUT = ROOT / 'JP' / 'repacked'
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
    """Keep the original CRLF/LF convention of the field being edited."""
    if '\r\n' in source_value and '\r' not in text:
        return text.replace('\n', '\r\n')
    return text


def bundle_rows(env):
    """(path_id, field, obj, data, value) for non-empty string fields, export order."""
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
    payload = json.loads((ROOT / 'JP' / 'payload.json').read_text(encoding='utf-8'))
    by_target = {b['target_record']['hash']: b for b in payload['bundles']}
    by_source = {b['source_record']['hash']: b for b in payload['bundles']}
    total_changed = 0
    for tsv in sorted(ED.glob('*.tsv')):
        meta = json.loads((ED / (tsv.stem + '.json')).read_text(encoding='utf-8'))
        target_name = meta['bundle']
        tgt_hash = target_name.split('.')[0]
        entry = by_target.get(tgt_hash)
        if not entry:
            print('SKIP no payload entry', target_name)
            continue
        src_hash = entry['source_record']['hash']
        source = SRC / (src_hash + '.bundle')
        if not source.is_file():
            print('SKIP missing CN source', source.name)
            continue
        edits = load_tsv(tsv)
        env = UnityPy.load(str(source))
        changed = 0
        seen = set()
        dirty = []
        for n, (path_id, field, obj, data, value) in enumerate(bundle_rows(env)):
            key = f'{path_id}:{field}:{n}'
            seen.add(key)
            text = edits.get(key)
            if text is None or text == value:
                continue
            text = match_line_endings(value, text)
            setattr(data, field, text)
            dirty.append(data)
            changed += 1
        unmatched = set(edits) - seen
        if unmatched:
            print('WARN unmatched', len(unmatched), list(unmatched)[:2])
        if changed:
            for data in dirty:
                data.save()
            raw = env.file.save(packer='lz4')
            raw = raw if isinstance(raw, bytes) else raw.encode('utf-8')
            (OUT / target_name).write_bytes(raw)
            print('WROTE', target_name, 'changed', changed, 'bytes', len(raw))
        else:
            print('UNCHANGED', target_name)
        total_changed += changed
    print('CHANGED_TOTAL', total_changed)


if __name__ == '__main__':
    main()
