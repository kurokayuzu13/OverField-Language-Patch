#!/usr/bin/env python3
"""Portable, offline OverField English patch installer (Python 3.10+).

Default operation is read-only. Only --apply or --restore writes game files.
No original caches are removed. Close the game before either write operation.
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

REVISION = '2026-11-25-19-54-41'
SUPPORTED_REVISIONS = ('2026-11-25-19-54-41', '2026-12-04-03-00-00')
SERVER_REVISION = '2026-11-25-19-54-41'
PACKAGE = Path('launcher_Data/yoo/DefaultPackage')
RECORD_KEYS = {'name', 'unity_crc', 'hash', 'crc', 'size', 'encrypted', 'tags', 'deps'}
LANGUAGES = {'en': 'english', 'ja': 'japanese', 'ko': 'korean', 'zh': 'chinese'}


class InstallError(ValueError):
    """A failed compatibility, integrity, or safety check."""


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
            'Payload must contain a full bundle record')
    require(isinstance(record['name'], str) and record['name'], 'Invalid bundle name')
    for key, length in [('hash', 32), ('crc', 8)]:
        require(isinstance(record[key], str)
                and re.fullmatch('[0-9a-f]{%d}' % length, record[key]),
                'Invalid bundle ' + key)
    for key, maximum in [('size', 0xffffffff), ('unity_crc', 0xffffffff), ('encrypted', 255)]:
        require(type(record[key]) is int and 0 <= record[key] <= maximum,
                'Invalid bundle ' + key)
    require(isinstance(record['tags'], list)
            and all(isinstance(tag, str) for tag in record['tags']), 'Invalid bundle tags')
    require(isinstance(record['deps'], list)
            and all(type(dep) is int and 0 <= dep <= 0x7fffffff for dep in record['deps']),
            'Invalid bundle dependencies')


def json_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON key: ' + key)
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=json_no_duplicates)


def game_running():
    """Fail closed if a Windows/WSL process query cannot be completed."""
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
                        'Could not parse Windows process list')
                return any(re.fullmatch(r'(launcher|overfield)(-win64-shipping)?\.exe',
                                        row[0], re.IGNORECASE) for row in rows)
            except (OSError, subprocess.SubprocessError):
                pass
        raise InstallError('Cannot verify Windows processes; close the game and fix PowerShell/tasklist access')
    require(sys.platform.startswith('linux') and Path('/proc').is_dir(),
            'Process checking is supported on Windows, WSL, and Linux only')
    for entry in Path('/proc').iterdir():
        if entry.name.isdigit():
            try:
                name = (entry / 'comm').read_text().strip().lower()
                command = (entry / 'cmdline').read_bytes().lower()
            except FileNotFoundError:
                continue
            except PermissionError as error:
                raise InstallError('Cannot inspect process ' + entry.name) from error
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
        require(self.game.is_dir(), 'Game root does not exist: ' + str(self.game))
        self.manifest_dir = self.game / PACKAGE / 'ManifestFiles'
        self.version_path = self.manifest_dir / 'PackageManifest_DefaultPackage.version'
        self.cache_root = self.game / PACKAGE / 'CacheFiles'

    def contained(self, path, root=None):
        root = self.game if root is None else root
        require(path.resolve().is_relative_to(root.resolve()),
                'Path escapes its root (possibly a symlink): ' + str(path))
        return path

    def load_payload(self):
        payload = read_json(self.package / 'payload.json')
        require(isinstance(payload, dict) and payload.get('revision') in SUPPORTED_REVISIONS,
                'Unsupported payload revision')
        entries = payload['bundles'] if 'bundles' in payload else []
        require(isinstance(entries, list) and entries, 'Payload bundles must be a nonempty array')
        names, hashes = set(), {}
        for entry in entries:
            require(isinstance(entry, dict) and all(key in entry for key in
                    ('source_record', 'target_record', 'sha256', 'file')), 'Invalid payload entry')
            source, target = entry['source_record'], entry['target_record']
            validate_record(source)
            validate_record(target)
            require(source['name'] == target['name'], 'Source/target names differ')
            accepted = entry.get('accepted_records', [])
            require(isinstance(accepted, list), 'accepted_records must be an array')
            for record in accepted:
                validate_record(record)
                require(record['name'] == source['name'],
                        'accepted_records name mismatch: ' + source['name'])
            known = entry.get('known_records', {})
            require(isinstance(known, dict), 'known_records must be an object')
            for language, record in known.items():
                require(language in LANGUAGES, 'Unknown language in known_records: ' + language)
                validate_record(record)
                require(record['name'] == source['name'],
                        'known_records name mismatch: ' + source['name'])
                require(record not in accepted, 'Record listed twice for ' + source['name'])
            require(source['name'] not in names, 'Duplicate payload bundle name')
            names.add(source['name'])
            require(isinstance(entry['sha256'], str)
                    and re.fullmatch('[0-9a-f]{64}', entry['sha256']), 'Invalid payload SHA256')
            filename = entry['file']
            require(isinstance(filename, str) and '\\' not in filename and ':' not in filename,
                    'Invalid payload path')
            relative = PurePosixPath(filename)
            require(not relative.is_absolute() and '..' not in relative.parts
                    and len(relative.parts) == 2 and relative.parts[0] == 'bundles'
                    and relative.name == target['hash'] + '.bundle', 'Invalid payload bundle path')
            path = self.contained(self.package / filename, self.package)
            require(path.is_file(), 'Missing payload bundle: ' + filename)
            identity = file_identity(path)
            require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                    and identity['sha256'] == entry['sha256'],
                    'Payload hash/size/CRC mismatch: ' + filename)
            require(target['hash'] not in hashes or hashes[target['hash']] == identity,
                    'Conflicting content-addressed payloads')
            hashes[target['hash']] = identity
        return payload

    @staticmethod
    def query_server_revision(timeout=10):
        """Ask the login server which resource revision it currently expects.

        Mirrors the game's SyncGMConfig request. Returns the patch part of
        currentVersion (e.g. '2026-11-25-19-54-41') or None when the server
        cannot be reached. A None result means 'unknown', not 'roll back'.
        """
        import urllib.request as _ur
        url = 'http://server.of.yuuyuu.cc/dispatch/client_hot_update'
        body = json.dumps({'version': '2026-10-21-14-05-50', 'version2': '0',
                           'accountType': 9999, 'os': 0}).encode()
        data = None
        for request in (_ur.Request(url, data=body,
                                    headers={'Content-Type': 'application/json',
                                             'User-Agent': 'Mozilla/5.0',
                                             'Accept': 'application/json'}),
                        _ur.Request(url + '?version=2026-10-21-14-05-50&version2=0'
                                          '&accountType=9999&os=0',
                                    headers={'User-Agent': 'Mozilla/5.0',
                                             'Accept': 'application/json'})):
            try:
                with _ur.urlopen(request, timeout=timeout) as response:
                    data = json.load(response)
                break
            except Exception:  # noqa: BLE001
                data = None
        try:
            if data is None:
                raise ValueError('no answer')
            current = data.get('currentVersion', '')
            patch = current.split('_', 1)[-1]
            return patch if re.fullmatch(r'20[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{2}', patch) else None
        except Exception:  # noqa: BLE001
            return None

    HOT_OSS_URL = 'http://server.of.yuuyuu.cc/Resources'
    PROGRAM_VERSION = '2026-10-21-14-05-50'
    BACKUP_DIRS = ('PatchBackups', 'EnglishPatchBackups', 'JapanesePatchBackups', 'KoreanPatchBackups')

    def _manifest_triplet_ok(self, directory, revision):
        data = directory / f'PackageManifest_DefaultPackage_{revision}.bytes'
        digest_file = data.with_suffix('.hash')
        if not (data.is_file() and digest_file.is_file()):
            return None
        raw = data.read_bytes()
        if digest_file.read_bytes().decode('ascii').strip().lower() != digest(raw):
            return None
        document = manifest.parse(raw)
        if document['revision'] != revision or document['package'] != 'DefaultPackage':
            return None
        return raw

    def ensure_server_revision(self, revision):
        """Match the local resource pointer to the revision the server expects.

        Order: already correct -> switch to a local triplet -> restore the triplet
        from a backup -> download it from the hot update host. Returns
        (revision, version_bytes); never raises for a server problem, so a dead or
        changed server cannot break the patch.
        """
        if (self.game / '.ofp-no-server-sync').is_file():
            return revision, self.version_path.read_bytes()
        server_revision = self.query_server_revision()
        if server_revision is None:
            print('Server resource version unavailable; keeping %s.' % revision, file=sys.stderr)
            return revision, self.version_path.read_bytes()
        if server_revision == revision:
            return revision, self.version_path.read_bytes()

        raw = self._manifest_triplet_ok(self.manifest_dir, server_revision)
        source = 'local'
        if raw is None:
            import glob as _glob
            for folder in self.BACKUP_DIRS:
                root = self.game / folder
                if not root.is_dir():
                    continue
                pattern = str(root / '**' / f'PackageManifest_DefaultPackage_{server_revision}.bytes')
                for candidate in _glob.glob(pattern, recursive=True):
                    raw = self._manifest_triplet_ok(Path(candidate).parent, server_revision)
                    if raw is not None:
                        source = 'backup:' + str(Path(candidate).parent.name)
                        break
                if raw is not None:
                    break
        if raw is None:
            raw = self.download_manifest(server_revision)
            source = 'download'
        if raw is None:
            print('Server wants %s but it is not available locally or from the update host; '
                  'keeping %s.' % (server_revision, revision), file=sys.stderr)
            return revision, self.version_path.read_bytes()

        target = self.contained(self.manifest_dir / f'PackageManifest_DefaultPackage_{server_revision}.bytes')
        self.atomic_bytes(target, raw)
        self.atomic_bytes(target.with_suffix('.hash'), digest(raw).encode('ascii') + b'\n')
        self.atomic_bytes(self.version_path, server_revision.encode('ascii'))
        print('Resource version updated to %s (%s).' % (server_revision, source), file=sys.stderr)
        return server_revision, server_revision.encode('ascii')

    def download_manifest(self, revision):
        import urllib.request as _ur
        base = '%s/%s/PackageManifest_DefaultPackage_%s' % (self.HOT_OSS_URL, self.PROGRAM_VERSION, revision)
        try:
            with _ur.urlopen(_ur.Request(base + '.hash', headers={'User-Agent': 'Mozilla/5.0'}),
                             timeout=30) as response:
                expected = response.read().decode('ascii').strip().lower()
            with _ur.urlopen(_ur.Request(base + '.bytes', headers={'User-Agent': 'Mozilla/5.0'}),
                             timeout=120) as response:
                raw = response.read()
        except Exception as error:  # noqa: BLE001
            print('Manifest download failed for %s: %s' % (revision, error), file=sys.stderr)
            return None
        if digest(raw) != expected:
            print('Downloaded manifest checksum mismatch for %s.' % revision, file=sys.stderr)
            return None
        return raw

    def read_active(self):
        self.contained(self.version_path)
        version_bytes = self.version_path.read_bytes()
        revision = version_bytes.decode('ascii').strip()
        require(revision in SUPPORTED_REVISIONS, 'Incompatible active revision: ' + revision)
        revision, version_bytes = self.ensure_server_revision(revision)
        path = self.contained(self.manifest_dir / f'PackageManifest_DefaultPackage_{revision}.bytes')
        hash_path = self.contained(path.with_suffix('.hash'))
        raw, hash_bytes = path.read_bytes(), hash_path.read_bytes()
        require(hash_bytes.decode('ascii').strip().lower() == digest(raw), 'Manifest .hash mismatch')
        document = manifest.parse(raw)
        require(manifest.serialize(document) == raw, 'Manifest lossless roundtrip failed')
        require(document['revision'] == revision and document['package'] == 'DefaultPackage',
                'Manifest package/revision mismatch')
        names = [record['name'] for record in document['bundles']]
        require(len(names) == len(set(names)), 'Duplicate manifest bundle names')
        return {'document': document, 'raw': raw, 'hash': hash_bytes,
                'version': version_bytes, 'path': path, 'hash_path': hash_path}

    def cache_paths(self, target):
        directory = self.contained(self.cache_root / target['hash'][:2] / target['hash'])
        return self.contained(directory / '__data'), self.contained(directory / '__info')

    def verify_cache(self, entry):
        target = entry['target_record']
        data, info = self.cache_paths(target)
        require(data.is_file() and info.is_file(), 'Missing installed cache: ' + target['name'])
        identity = file_identity(data)
        require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                and identity['sha256'] == entry['sha256'], 'Installed cache content mismatch')
        require(info.read_bytes() == cache_info(target), 'Installed cache __info mismatch')

    def plan(self):
        payload = self.load_payload()
        active = self.read_active()
        document = copy.deepcopy(active['document'])
        by_name = {record['name']: index for index, record in enumerate(document['bundles'])}
        pending = 0
        cache_pending = 0
        for entry in payload['bundles']:
            source, target = entry['source_record'], entry['target_record']
            require(source['name'] in by_name, 'Missing manifest bundle: ' + source['name'])
            index = by_name[source['name']]
            current = document['bundles'][index]
            accepted = list(entry.get('accepted_records', []))
            accepted.extend(entry.get('known_records', {}).values())
            require(current == source or current == target or current in accepted,
                    'Incompatible full source record: ' + source['name'])
            if current != target:
                pending += 1
                document['bundles'][index] = copy.deepcopy(target)
            try:
                self.verify_cache(entry)
            except (InstallError, FileNotFoundError):
                cache_pending += 1
        raw = manifest.serialize(document)
        require(manifest.parse(raw) == document, 'Patched manifest roundtrip failed')
        return payload, active, raw, pending, cache_pending

    def payload_language(self):
        payload = read_json(self.package / 'payload.json')
        language = payload.get('language', 'en')
        require(language in LANGUAGES, 'Unsupported payload language: ' + str(language))
        return language

    def current_state(self):
        """Read-only classification of what is installed right now, per bundle."""
        payload = self.load_payload()
        active = self.read_active()
        self_language = payload.get('language', 'en')
        require(self_language in LANGUAGES, 'Unsupported payload language: ' + str(self_language))
        current = {r['name']: r for r in active['document']['bundles']}
        counts = {'original': 0, 'unknown': 0}
        for code in LANGUAGES:
            counts[code] = 0
        unknown = []
        matched = []
        for entry in payload['bundles']:
            name = entry['source_record']['name']
            record = current.get(name)
            known = entry.get('known_records', {})
            if record is None:
                counts['unknown'] += 1
                unknown.append(name)
                continue
            labels = set()
            if record == entry['target_record']:
                labels.add(self_language)
            if record == entry['source_record']:
                labels.add('original')
            for code, value in known.items():
                if record == value:
                    labels.add(code)
            if not labels:
                counts['unknown'] += 1
                unknown.append(name)
                continue
            matched.append(labels)
            for label in labels:
                counts[label] += 1
        total = len(payload['bundles'])
        if counts['unknown'] or len(matched) != total:
            verdict = 'unknown-patch'
        elif all(self_language in labels for labels in matched):
            verdict = LANGUAGES[self_language] + '-patch-installed'
        elif all('original' in labels for labels in matched):
            verdict = 'unmodified-chinese-client'
        else:
            other = [code for code in LANGUAGES
                     if code != self_language and all(code in labels for labels in matched)]
            verdict = (LANGUAGES[other[0]] + '-patch-installed') if other else 'mixed'
        return {'verdict': verdict, 'payload_language': LANGUAGES[self_language],
                'bundles_total': total, 'counts': counts,
                'unrecognised_bundles': unknown}

    def check(self):
        _, active, _, pending, cache_pending = self.plan()
        state = self.current_state()
        return {'status': 'already-installed' if pending == cache_pending == 0 else 'ready',
                'pending': pending, 'cache_pending': cache_pending,
                'revision': active['document']['revision'],
                'installed': state}

    @contextmanager
    def write_lock(self):
        lock = self.contained(self.game / '.EnglishPatchInstaller.lock')
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as error:
            raise InstallError('Installer lock exists; ensure no installer is running before removing ' + str(lock)) from error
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
                    'Existing target cache differs; refusing to overwrite ' + str(data_path))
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
                        and identity['sha256'] == entry['sha256'], 'Payload changed while copying')
                require(not data_path.exists(), 'Target cache appeared while copying')
                os.replace(temporary, data_path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        info = cache_info(target)
        if info_path.exists():
            require(info_path.read_bytes() == info,
                    'Existing target cache metadata differs; refusing to overwrite ' + str(info_path))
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
                'Active manifest triplet changed during installation; retry after closing updater')

    def backup(self, active, installed):
        directory = self.contained(self.game / 'PatchBackups' / 'unmodified')
        directory.mkdir(parents=True, exist_ok=True)
        names = {'manifest': active['path'].name, 'hash': active['hash_path'].name,
                 'version': self.version_path.name}
        for name, data in [('manifest', active['raw']), ('hash', active['hash']),
                           ('version', active['version'])]:
            self.atomic_bytes(directory / names[name], data)
        state = {'format': 1, 'revision': active['document']['revision'], 'game': str(self.game), 'files': names,
                 'original': self.identity_triplet(active['raw'], active['hash'], active['version']),
                 'installed': self.identity_triplet(installed, digest(installed).encode('ascii'), active['version'])}
        self.atomic_bytes(directory / 'state.json', (json.dumps(state, indent=2) + '\n').encode())
        return directory

    def commit(self, active, raw, hash_bytes, version, verify):
        self.assert_unchanged(active)
        require(not game_running(), 'Game is running; close launcher.exe/OverField before writing')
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
                raise InstallError('Commit failed AND rollback failed; restore the saved manifest triplet manually: '
                                   + str(rollback_error)) from error
            raise

    def apply(self):
        require(not game_running(), 'Game is running; close launcher.exe/OverField before applying')
        with self.write_lock():
            payload, active, installed, pending, cache_pending = self.plan()
            if pending == cache_pending == 0:
                return {'status': 'already-installed', 'revision': active['document']['revision']}
            # Backup exists before any cache or manifest writes. Existing caches are never removed.
            directory = self.backup(active, installed)
            for entry in payload['bundles']:
                self.stage_cache(entry)

            def verify():
                current = self.read_active()
                require(current['raw'] == installed and current['version'] == active['version'],
                        'Installed manifest verification failed')
                for entry in payload['bundles']:
                    self.verify_cache(entry)

            self.commit(active, installed, digest(installed).encode('ascii'), active['version'], verify)
            return {'status': 'installed', 'revision': active['document']['revision'], 'changed_records': pending,
                    'backup': str(directory)}

    def restore(self, directory):
        require(not game_running(), 'Game is running; close launcher.exe/OverField before restoring')
        with self.write_lock():
            directory = Path(directory).resolve()
            require(directory.is_dir(), 'Backup directory does not exist')
            state = read_json(directory / 'state.json')
            require(isinstance(state, dict) and state.get('format') == 1 and state.get('revision') in SUPPORTED_REVISIONS
                    and Path(state.get('game', '')).resolve() == self.game,
                    'Backup is not for this installation/revision')
            active = self.read_active()
            names = {'manifest': active['path'].name, 'hash': active['hash_path'].name,
                     'version': self.version_path.name}
            require(state.get('files') == names, 'Unexpected backup file names')
            originals = {key: self.contained(directory / name, directory).read_bytes()
                         for key, name in names.items()}
            original_identity = self.identity_triplet(originals['manifest'], originals['hash'], originals['version'])
            require(original_identity == state.get('original'), 'Backup checksum mismatch')
            document = manifest.parse(originals['manifest'])
            require(manifest.serialize(document) == originals['manifest']
                    and document['revision'] in SUPPORTED_REVISIONS and document['package'] == 'DefaultPackage'
                    and digest(originals['manifest']) == originals['hash'].decode('ascii').strip().lower()
                    and originals['version'].decode('ascii').strip() in SUPPORTED_REVISIONS,
                    'Invalid backup manifest triplet')
            current_identity = self.identity_triplet(active['raw'], active['hash'], active['version'])
            require(current_identity == state.get('installed'),
                    'Current manifest differs from installed state; refusing to revert unrelated changes')

            def verify():
                restored = self.read_active()
                require(self.identity_triplet(restored['raw'], restored['hash'], restored['version'])
                        == original_identity, 'Restored manifest verification failed')

            self.commit(active, originals['manifest'], originals['hash'], originals['version'], verify)
            return {'status': 'restored', 'backup': str(directory), 'caches': 'preserved'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', type=Path, required=True, help='OverField installation root')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--check', action='store_true', help='Read-only validation (default)')
    actions.add_argument('--apply', action='store_true', help='Install after backing up the manifest')
    actions.add_argument('--restore', metavar='BACKUP_DIR', type=Path, help='Restore an installer backup')
    args = parser.parse_args(argv)
    try:
        installer = Installer(args.game)
        result = installer.restore(args.restore) if args.restore else (
            installer.apply() if args.apply else installer.check())
        print(json.dumps(result, indent=2))
        installed = result.get('installed')
        if installed:
            names = {'unmodified-chinese-client': 'no patch (original Chinese client)',
                     'english-patch-installed': 'English patch installed',
                     'japanese-patch-installed': 'Japanese patch installed',
                     'korean-patch-installed': 'Korean patch installed',
                     'chinese-patch-installed': 'Chinese patch installed',
                     'unknown-patch': 'unknown patch (bundle state not recognised)',
                     'mixed': 'mixed state (patched and original bundles together)'}
            print('Installed state: ' + names[installed['verdict']]
                  + ' (%d of %d bundle records matched)' % (
                      sum(installed['counts'][code] for code in LANGUAGES),
                      installed['bundles_total']), file=sys.stderr)
        return 0
    except (InstallError, OSError, ValueError, KeyError, TypeError, struct.error) as error:
        print('ERROR: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
