#!/usr/bin/env python3
"""ポータブルでオフラインな OverField 英語パッチインストーラー (Python 3.10+)。

既定の動作は読み取り専用です。--apply または --restore だけがゲームファイルを書き込みます。
元のキャッシュは削除されません。どちらの書き込み操作の前にもゲームを閉じてください。
"""
import argparse
import base64
import copy
import hashlib
import json
import datetime
import tempfile
import uuid
from contextlib import contextmanager
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import sys
import zlib

import manifest

REVISION = '2026-12-04-03-00-00'
PACKAGE = Path('launcher_Data/yoo/DefaultPackage')
RECORD_KEYS = {'name', 'unity_crc', 'hash', 'crc', 'size', 'encrypted', 'tags', 'deps'}


class InstallError(ValueError):
    """互換性・整合性・安全性チェックに失敗した。"""


def require(condition, message):
    if not condition:
        raise InstallError(message)


def digest(data):
    return hashlib.md5(data).hexdigest()


def file_identity(path):
    md5, sha, crc, size = hashlib.md5(), hashlib.sha256(), 0, 0
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            md5.update(chunk)
            sha.update(chunk)
            crc = zlib.crc32(chunk, crc)
            size += len(chunk)
    return {'hash': md5.hexdigest(), 'sha256': sha.hexdigest(),
            'crc': struct.pack('<I', crc).hex(), 'size': size}


def cache_info(record):
    return (b'\x08\x00' + record['crc'].encode('ascii')
            + struct.pack('<I', record['size']) + b'\x00' * 4)


def validate_record(record):
    require(isinstance(record, dict) and set(record) == RECORD_KEYS,
            'ペイロードには完全なバンドルレコードが必要です')
    require(isinstance(record['name'], str) and record['name'], '無効なバンドル名')
    for key, length in [('hash', 32), ('crc', 8)]:
        require(isinstance(record[key], str)
                and re.fullmatch('[0-9a-f]{%d}' % length, record[key]),
                '無効なバンドル ' + key)
    for key, maximum in [('size', 0xffffffff), ('unity_crc', 0xffffffff), ('encrypted', 255)]:
        require(type(record[key]) is int and 0 <= record[key] <= maximum,
                '無効なバンドル ' + key)
    require(isinstance(record['tags'], list)
            and all(isinstance(tag, str) for tag in record['tags']), '無効なバンドルタグ')
    require(isinstance(record['deps'], list)
            and all(type(dep) is int and 0 <= dep <= 0x7fffffff for dep in record['deps']),
            '無効なバンドル依存関係')


def json_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'JSON キーの重複: ' + key)
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=json_no_duplicates)


def game_running():
    """Windows/WSL のプロセス問い合わせを完了できない場合はフェイルクローズする。"""
    wsl = sys.platform.startswith('linux') and 'microsoft' in Path(
        '/proc/sys/kernel/osrelease').read_text().lower()
    if os.name == 'nt' or wsl:
        powershell = shutil.which('powershell.exe')
        if not powershell and wsl:
            candidate = Path('/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
            if candidate.is_file():
                powershell = str(candidate)
        if powershell:
            script = ("$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';"
                      "$p=@(Get-CimInstance Win32_Process | Where-Object {"
                      "$_.Name -match '^(launcher|overfield)(-win64-shipping)?\\.exe$'});"
                      "if($p.Count -gt 0){Write-Output 'RUNNING'}else{Write-Output 'CLOSED'}")
            encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
            try:
                result = subprocess.run([powershell, '-NoProfile', '-NonInteractive',
                                         '-EncodedCommand', encoded], capture_output=True,
                                        timeout=30, check=True)
                answer = result.stdout.decode('utf-8-sig').strip()
                if answer in ('RUNNING', 'CLOSED'):
                    return answer == 'RUNNING'
            except (OSError, subprocess.SubprocessError, UnicodeError):
                pass
        tasklist = shutil.which('tasklist.exe')
        if not tasklist and wsl:
            candidate = Path('/mnt/c/Windows/System32/tasklist.exe')
            if candidate.is_file():
                tasklist = str(candidate)
        if tasklist:
            try:
                result = subprocess.run([tasklist, '/FO', 'CSV', '/NH'],
                                        capture_output=True, timeout=30, check=True)
                # ASCII process names survive every Windows OEM/ANSI code page.
                output = result.stdout.decode('ascii', errors='replace')
                import csv
                rows = list(csv.reader(output.splitlines()))
                require(rows and all(len(row) >= 2 and row[1].isdigit() for row in rows),
                        'Windows のプロセス一覧を解析できませんでした')
                return any(re.fullmatch(r'(launcher|overfield)(-win64-shipping)?\.exe',
                                        row[0], re.IGNORECASE) for row in rows)
            except (OSError, subprocess.SubprocessError):
                pass
        raise InstallError('Windows のプロセスを確認できません。ゲームを閉じ、PowerShell/tasklist へのアクセスを修正してください')
    require(sys.platform.startswith('linux') and Path('/proc').is_dir(),
            'プロセス確認は Windows・WSL・Linux のみ対応しています')
    for entry in Path('/proc').iterdir():
        if entry.name.isdigit():
            try:
                name = (entry / 'comm').read_text().strip().lower()
                command = (entry / 'cmdline').read_bytes().lower()
            except FileNotFoundError:
                continue
            except PermissionError as error:
                raise InstallError('プロセス ' + entry.name + ' を検査できません') from error
            if name in ('launcher', 'launcher.exe', 'overfield', 'overfield.exe'):
                return True
            if any(part.rsplit(b'/', 1)[-1] in (b'launcher.exe', b'overfield.exe')
                   for part in command.split(b'\x00')):
                return True
    return False


class Installer:
    def __init__(self, game, package=None):
        self.game = Path(game).resolve()
        self.package = Path(package or Path(__file__).resolve().parent).resolve()
        require(self.game.is_dir(), 'ゲームのルートが存在しません: ' + str(self.game))
        self.manifest_dir = self.game / PACKAGE / 'ManifestFiles'
        self.version_path = self.manifest_dir / 'PackageManifest_DefaultPackage.version'
        self.cache_root = self.game / PACKAGE / 'CacheFiles'

    def contained(self, path, root=None):
        root = self.game if root is None else root
        require(path.resolve().is_relative_to(root.resolve()),
                'パスがルートの外に出ています（シンボリックリンクの可能性）: ' + str(path))
        return path

    def load_payload(self):
        payload = read_json(self.package / 'payload.json')
        require(isinstance(payload, dict) and payload.get('revision') == REVISION,
                '未対応のペイロードリビジョン')
        entries = payload['bundles'] if 'bundles' in payload else []
        require(isinstance(entries, list) and entries, 'ペイロードのバンドルは空でない配列である必要があります')
        names, hashes = set(), {}
        for entry in entries:
            require(isinstance(entry, dict) and all(key in entry for key in
                    ('source_record', 'target_record', 'sha256', 'file')), '無効なペイロードエントリ')
            source, target = entry['source_record'], entry['target_record']
            validate_record(source)
            validate_record(target)
            require(source['name'] == target['name'], 'ソースとターゲットの名前が異なります')
            require(source['name'] not in names, 'ペイロードのバンドル名が重複しています')
            names.add(source['name'])
            require(isinstance(entry['sha256'], str)
                    and re.fullmatch('[0-9a-f]{64}', entry['sha256']), '無効なペイロード SHA256')
            filename = entry['file']
            require(isinstance(filename, str) and '\\' not in filename and ':' not in filename,
                    '無効なペイロードパス')
            relative = PurePosixPath(filename)
            require(not relative.is_absolute() and '..' not in relative.parts
                    and len(relative.parts) == 2 and relative.parts[0] == 'bundles'
                    and relative.name == target['hash'] + '.bundle', '無効なペイロードのバンドルパス')
            path = self.contained(self.package / filename, self.package)
            require(path.is_file(), 'ペイロードのバンドルが見つかりません: ' + filename)
            identity = file_identity(path)
            require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                    and identity['sha256'] == entry['sha256'],
                    'ペイロードのハッシュ/サイズ/CRC が一致しません: ' + filename)
            require(target['hash'] not in hashes or hashes[target['hash']] == identity,
                    'コンテンツアドレス指定のペイロードが競合しています')
            hashes[target['hash']] = identity
        return payload

    def read_active(self):
        self.contained(self.version_path)
        version_bytes = self.version_path.read_bytes()
        revision = version_bytes.decode('ascii').strip()
        require(revision == REVISION, '非互換のアクティブリビジョン: ' + revision)
        path = self.contained(self.manifest_dir / f'PackageManifest_DefaultPackage_{revision}.bytes')
        hash_path = self.contained(path.with_suffix('.hash'))
        raw, hash_bytes = path.read_bytes(), hash_path.read_bytes()
        require(hash_bytes.decode('ascii').strip().lower() == digest(raw), 'マニフェスト .hash が一致しません')
        document = manifest.parse(raw)
        require(manifest.serialize(document) == raw, 'マニフェストのロスレス往復変換に失敗しました')
        require(document['revision'] == revision and document['package'] == 'DefaultPackage',
                'マニフェストのパッケージ/リビジョンが一致しません')
        names = [record['name'] for record in document['bundles']]
        require(len(names) == len(set(names)), 'マニフェスト内でバンドル名が重複しています')
        return {'document': document, 'raw': raw, 'hash': hash_bytes,
                'version': version_bytes, 'path': path, 'hash_path': hash_path}

    def cache_paths(self, target):
        directory = self.contained(self.cache_root / target['hash'][:2] / target['hash'])
        return self.contained(directory / '__data'), self.contained(directory / '__info')

    def verify_cache(self, entry):
        target = entry['target_record']
        data, info = self.cache_paths(target)
        require(data.is_file() and info.is_file(), 'インストール済みキャッシュが見つかりません: ' + target['name'])
        identity = file_identity(data)
        require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                and identity['sha256'] == entry['sha256'], 'インストール済みキャッシュの内容が一致しません')
        require(info.read_bytes() == cache_info(target), 'インストール済みキャッシュの __info が一致しません')

    def plan(self):
        payload = self.load_payload()
        active = self.read_active()
        document = copy.deepcopy(active['document'])
        by_name = {record['name']: index for index, record in enumerate(document['bundles'])}
        pending = 0
        cache_pending = 0
        for entry in payload['bundles']:
            source, target = entry['source_record'], entry['target_record']
            require(source['name'] in by_name, 'マニフェストのバンドルが見つかりません: ' + source['name'])
            index = by_name[source['name']]
            current = document['bundles'][index]
            require(current == source or current == target,
                    '非互換の完全なソースレコード: ' + source['name'])
            if current != target:
                pending += 1
                document['bundles'][index] = copy.deepcopy(target)
            try:
                self.verify_cache(entry)
            except (InstallError, FileNotFoundError):
                cache_pending += 1
        raw = manifest.serialize(document)
        require(manifest.parse(raw) == document, 'パッチ後のマニフェスト往復変換に失敗しました')
        return payload, active, raw, pending, cache_pending

    def check(self):
        _, _, _, pending, cache_pending = self.plan()
        return {'status': 'already-installed' if pending == cache_pending == 0 else 'ready',
                'pending': pending, 'cache_pending': cache_pending, 'revision': REVISION}

    @contextmanager
    def write_lock(self):
        lock = self.contained(self.game / '.EnglishPatchInstaller.lock')
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as error:
            raise InstallError('インストーラーのロックが存在します。実行中のインストーラーがないことを確認してから削除してください: ' + str(lock)) from error
        try:
            with os.fdopen(descriptor, 'w') as stream:
                stream.write(str(os.getpid()))
            yield
        finally:
            lock.unlink()

    def atomic_bytes(self, path, data):
        self.contained(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix='.englishpatch-', dir=path.parent)
        try:
            with os.fdopen(descriptor, 'wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def stage_cache(self, entry):
        target = entry['target_record']
        data_path, info_path = self.cache_paths(target)
        if data_path.exists():
            identity = file_identity(data_path)
            require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                    and identity['sha256'] == entry['sha256'],
                    '既存のターゲットキャッシュが異なります。上書きを拒否します: ' + str(data_path))
        else:
            source = self.package / entry['file']
            data_path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(prefix='.englishpatch-', dir=data_path.parent)
            try:
                with os.fdopen(descriptor, 'wb') as destination, source.open('rb') as stream:
                    shutil.copyfileobj(stream, destination, 1024 * 1024)
                    destination.flush()
                    os.fsync(destination.fileno())
                identity = file_identity(Path(temporary))
                require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                        and identity['sha256'] == entry['sha256'], 'コピー中にペイロードが変更されました')
                require(not data_path.exists(), 'コピー中にターゲットキャッシュが現れました')
                os.replace(temporary, data_path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        info = cache_info(target)
        if info_path.exists():
            require(info_path.read_bytes() == info,
                    '既存のターゲットキャッシュのメタデータが異なります。上書きを拒否します: ' + str(info_path))
        else:
            self.atomic_bytes(info_path, info)
        self.verify_cache(entry)

    @staticmethod
    def identity_triplet(raw, hash_bytes, version):
        return {name: hashlib.sha256(data).hexdigest() for name, data in
                [('manifest', raw), ('hash', hash_bytes), ('version', version)]}

    def assert_unchanged(self, active):
        require(active['path'].read_bytes() == active['raw']
                and active['hash_path'].read_bytes() == active['hash']
                and self.version_path.read_bytes() == active['version'],
                'インストール中にアクティブなマニフェスト三つ組が変更されました。アップデーターを閉じて再試行してください')

    def backup(self, active, installed):
        directory = self.contained(self.game / 'EnglishPatchBackups' /
                                  (datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
                                   + '-' + uuid.uuid4().hex[:8]))
        directory.mkdir(parents=True, exist_ok=False)
        names = {'manifest': active['path'].name, 'hash': active['hash_path'].name,
                 'version': self.version_path.name}
        for name, data in [('manifest', active['raw']), ('hash', active['hash']),
                           ('version', active['version'])]:
            self.atomic_bytes(directory / names[name], data)
        state = {'format': 1, 'revision': REVISION, 'game': str(self.game), 'files': names,
                 'original': self.identity_triplet(active['raw'], active['hash'], active['version']),
                 'installed': self.identity_triplet(installed, digest(installed).encode('ascii'), active['version'])}
        self.atomic_bytes(directory / 'state.json', (json.dumps(state, indent=2) + '\n').encode())
        return directory

    def commit(self, active, raw, hash_bytes, version, verify):
        self.assert_unchanged(active)
        require(not game_running(), 'ゲームが実行中です。書き込みの前に launcher.exe/OverField を閉じてください')
        self.assert_unchanged(active)
        try:
            self.atomic_bytes(active['path'], raw)
            self.atomic_bytes(active['hash_path'], hash_bytes)
            if version != active['version']:
                self.atomic_bytes(self.version_path, version)
            verify()
        except BaseException as error:
            try:
                self.atomic_bytes(active['path'], active['raw'])
                self.atomic_bytes(active['hash_path'], active['hash'])
                self.atomic_bytes(self.version_path, active['version'])
                self.assert_unchanged(active)
            except BaseException as rollback_error:
                raise InstallError('コミットに失敗し、ロールバックにも失敗しました。保存されたマニフェスト三つ組を手動で復元してください: '
                                   + str(rollback_error)) from error
            raise

    def apply(self):
        require(not game_running(), 'ゲームが実行中です。適用の前に launcher.exe/OverField を閉じてください')
        with self.write_lock():
            payload, active, installed, pending, cache_pending = self.plan()
            if pending == cache_pending == 0:
                return {'status': 'already-installed', 'revision': REVISION}
            # キャッシュやマニフェストの書き込み前にバックアップが作られる。既存のキャッシュは決して削除しない。
            directory = self.backup(active, installed)
            for entry in payload['bundles']:
                self.stage_cache(entry)

            def verify():
                current = self.read_active()
                require(current['raw'] == installed and current['version'] == active['version'],
                        'インストール済みマニフェストの検証に失敗しました')
                for entry in payload['bundles']:
                    self.verify_cache(entry)

            self.commit(active, installed, digest(installed).encode('ascii'), active['version'], verify)
            return {'status': 'installed', 'revision': REVISION, 'changed_records': pending,
                    'backup': str(directory)}

    def restore(self, directory):
        require(not game_running(), 'ゲームが実行中です。復元の前に launcher.exe/OverField を閉じてください')
        with self.write_lock():
            directory = Path(directory).resolve()
            require(directory.is_dir(), 'バックアップディレクトリが存在しません')
            state = read_json(directory / 'state.json')
            require(isinstance(state, dict) and state.get('format') == 1 and state.get('revision') == REVISION
                    and Path(state.get('game', '')).resolve() == self.game,
                    'このバックアップはこのインストール/リビジョンのものではありません')
            active = self.read_active()
            names = {'manifest': active['path'].name, 'hash': active['hash_path'].name,
                     'version': self.version_path.name}
            require(state.get('files') == names, '予期しないバックアップのファイル名です')
            originals = {key: self.contained(directory / name, directory).read_bytes()
                         for key, name in names.items()}
            original_identity = self.identity_triplet(originals['manifest'], originals['hash'], originals['version'])
            require(original_identity == state.get('original'), 'Backup checksum mismatch')
            document = manifest.parse(originals['manifest'])
            require(manifest.serialize(document) == originals['manifest']
                    and document['revision'] == REVISION and document['package'] == 'DefaultPackage'
                    and digest(originals['manifest']) == originals['hash'].decode('ascii').strip().lower()
                    and originals['version'].decode('ascii').strip() == REVISION,
                    '無効なバックアップのマニフェスト三つ組です')
            current_identity = self.identity_triplet(active['raw'], active['hash'], active['version'])
            require(current_identity == state.get('installed'),
                    '現在のマニフェストがインストール済み状態と異なります。無関係な変更を元に戻すことを拒否します')

            def verify():
                restored = self.read_active()
                require(self.identity_triplet(restored['raw'], restored['hash'], restored['version'])
                        == original_identity, '復元したマニフェストの検証に失敗しました')

            self.commit(active, originals['manifest'], originals['hash'], originals['version'], verify)
            return {'status': 'restored', 'backup': str(directory), 'caches': 'preserved'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', type=Path, required=True, help='OverField のインストールルート')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--check', action='store_true', help='読み取り専用の検証（既定）')
    actions.add_argument('--apply', action='store_true', help='マニフェストをバックアップしてからインストール')
    actions.add_argument('--restore', metavar='BACKUP_DIR', type=Path, help='インストーラーのバックアップを復元')
    args = parser.parse_args(argv)
    try:
        installer = Installer(args.game)
        result = installer.restore(args.restore) if args.restore else (
            installer.apply() if args.apply else installer.check())
        print(json.dumps(result, indent=2))
        return 0
    except (InstallError, OSError, ValueError, KeyError, TypeError, struct.error) as error:
        print('ERROR: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
