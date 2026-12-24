"""Validate the in-place payload and package the release zip.

Usage: python build_release.py [--out DIR]
"""
import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LABEL = 'English'  # replaced per branch by the release builder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(ROOT / 'dist'))
    args = ap.parse_args()
    meta = json.loads((ROOT / 'payload.json').read_text(encoding='utf-8'))
    for bundle in meta['bundles']:
        path = ROOT / bundle['file']
        data = path.read_bytes()
        if (hashlib.sha256(data).hexdigest() != bundle['sha256']
                or len(data) != bundle['size']):
            raise ValueError('Bundle integrity failure: %s' % path.name)
    files = [ROOT / n for n in ('install.cmd', 'install.py', 'manifest.py', 'payload.json',
                                'README.md', 'INSTALL.txt', 'release-notes.md')]
    files.extend(sorted((ROOT / 'reports').glob('*.json')))
    files.extend(sorted((ROOT / 'tests').glob('*.py')))
    files.extend(sorted((ROOT / 'String').glob('*.json')))
    files.append(ROOT / 'sheet' / 'OverField-Translation-Master.xlsx')
    files.extend(ROOT / bundle['file'] for bundle in meta['bundles'])
    out = Path(args.out) / ('OverField-%s-Patch-%s.zip' % (LABEL, meta['patch_version']))
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED, compresslevel=3) as z:
        for path in files:
            z.write(path, path.relative_to(ROOT).as_posix())
    print(json.dumps({'archive': str(out), 'size': out.stat().st_size,
                      'members': len(files),
                      'sha256': hashlib.sha256(out.read_bytes()).hexdigest()}, indent=2))


if __name__ == '__main__':
    main()
