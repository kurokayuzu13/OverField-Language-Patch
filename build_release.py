"""Package the verified release payload. Binary bundles stay outside Git."""
import hashlib
import json
from pathlib import Path
import zipfile
import zlib

ROOT = Path(__file__).resolve().parent
VERSION = 'v0.1.2'


def main():
    metadata = json.loads((ROOT / 'payload.json').read_text(encoding='utf-8'))
    if metadata['patch_version'] != VERSION:
        raise ValueError('payload patch_version does not match the builder VERSION')
    files = [ROOT / name for name in ('install.cmd', 'install.py', 'manifest.py', 'payload.json', 'README.md', 'INSTALL.txt')]
    files.extend(sorted((ROOT / 'reports').glob('*.json')))
    for bundle in metadata['bundles']:
        path = ROOT / bundle['file']
        data = path.read_bytes()
        target = bundle['target_record']
        if (hashlib.md5(data).hexdigest() != target['hash']
                or hashlib.sha256(data).hexdigest() != bundle['sha256']
                or len(data) != target['size']
                or zlib.crc32(data).to_bytes(4, 'little').hex() != target['crc']):
            raise ValueError(f'bundle integrity error: {path.name}')
        files.append(path)
    for path in files:
        if not path.is_file():
            raise FileNotFoundError(path)
    output = ROOT / 'dist' / f'OverField-Japanese-Patch-{VERSION}.zip'
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None or len(archive.namelist()) != len(files):
            raise ValueError('release archive integrity check failed')
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    checksum = output.parent / 'SHA256SUMS-ja.txt'
    with checksum.open('x', encoding='ascii', newline='\n') as stream:
        stream.write(f'{digest}  {output.name}\n')
    print(json.dumps({'archive': str(output), 'size': output.stat().st_size,
                      'sha256': digest, 'bundles': len(metadata['bundles']),
                      'archive_members': len(files)}, indent=2))


if __name__ == '__main__':
    main()
