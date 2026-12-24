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

REVISION = '2026-12-04-03-00-00'
SUPPORTED_REVISIONS = ('2026-12-04-03-00-00',)
SERVER_REVISION = '2026-11-25-19-54-41'
PACKAGE = Path('launcher_Data/yoo/DefaultPackage')
RECORD_KEYS = {'name', 'unity_crc', 'hash', 'crc', 'size', 'encrypted', 'tags', 'deps'}
LANGUAGES = {'en': 'english', 'ja': 'japanese', 'ko': 'korean', 'zh': 'chinese'}
LANG_LABEL = {'en': 'English', 'ja': 'Japanese', 'ko': 'Korean', 'zh': 'Chinese'}

VERDICTS = {'unmodified-chinese-client': 'no patch - original Chinese client',
            'english-patch-installed': 'English patch installed',
            'japanese-patch-installed': 'Japanese patch installed',
            'korean-patch-installed': 'Korean patch installed',
            'chinese-patch-installed': 'Chinese patch installed',
            'unknown-patch': 'unknown patch - bundle state not recognised',
            'mixed': 'mixed state - patched and original bundles together'}



class InstallError(ValueError):
    """A failed compatibility, integrity, or safety check."""


def require(condition, message):
    if not condition:
        raise InstallError(message)


PROGRESS_ENABLED = False
PROGRESS_WIDTH = 30


def progress(done, total, label=''):
    """Render one updating `[x%]####` bar on stderr.

    A no-op unless --progress was passed, so library use and the unit tests
    never write to stderr. Always terminated with a newline once complete, so
    the human report that follows starts on a clean line.
    """
    if not PROGRESS_ENABLED or not total:
        return
    ratio = min(max(done / total, 0.0), 1.0)
    filled = int(round(ratio * PROGRESS_WIDTH))
    bar = '#' * filled + '.' * (PROGRESS_WIDTH - filled)
    ending = '\n' if done >= total else ''
    sys.stderr.write('\r[%3d%%]%s %s%s' % (int(ratio * 100), bar, label, ending))
    sys.stderr.flush()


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


def _path_forms(path):
    """Long and 8.3 short spellings of one directory, for prefix matching.

    Windows reports a process path in whichever form the process was launched
    with -- `C:\\Users\\ADMINI~1\\...` or `C:\\Users\\Administrator\\...`. Both
    spellings name the same folder, so the scope check has to accept either one
    or a running game looks closed.
    """
    forms = []
    try:
        resolved = str(Path(path).resolve())
    except (OSError, ValueError):
        return forms
    forms.append(resolved)
    if os.name == 'nt':
        try:
            import ctypes
            buffer = ctypes.create_unicode_buffer(32768)
            written = ctypes.windll.kernel32.GetShortPathNameW(
                resolved, buffer, len(buffer))
            if written and buffer.value and buffer.value not in forms:
                forms.append(buffer.value)
        except (AttributeError, OSError, ValueError):
            pass
    return forms


# Process names OverField ships. `launcher.exe` alone is too generic to act on
# without a path, so it only counts when its executable sits in the game folder.
GAME_PROCESS_NAMES = ('launcher.exe', 'overfield-win64-shipping.exe')


def _long_path(path):
    """Expand an 8.3 short spelling (`ADMINI~1`) into its long form."""
    if os.name != 'nt' or not path:
        return path
    try:
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        written = ctypes.windll.kernel32.GetLongPathNameW(path, buffer, len(buffer))
        if written and buffer.value:
            return buffer.value
    except (AttributeError, OSError, ValueError):
        pass
    return path


def _scoped(executable, scope_forms):
    """True when `executable` lives under one of `scope_forms`."""
    if not executable:
        return False
    lowered = _long_path(executable).replace('/', '\\').lower()
    for form in scope_forms:
        prefix = _long_path(form).replace('/', '\\').lower().rstrip('\\') + '\\'
        if lowered.startswith(prefix):
            return True
    return False


def game_running(root=None):
    """True when this OverField installation is still running.

    `root` is the game directory. When it is supplied a candidate process only
    counts if its executable lives under that directory. Matching the bare
    process name alone flags every unrelated `launcher.exe` on the machine,
    which is the false positive that made the installer refuse a closed game.
    """
    scope_forms = _path_forms(root) if root is not None else []
    wsl = sys.platform.startswith('linux') and 'microsoft' in Path(
        '/proc/sys/kernel/osrelease').read_text().lower()
    if os.name == 'nt' or wsl:
        powershell = shutil.which('powershell.exe')
        if not powershell and wsl:
            candidate = Path('/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
            if candidate.is_file():
                powershell = str(candidate)
        if powershell:
            # PowerShell only reports pid/name/path; the folder test happens in
            # Python so no path ever has to be embedded in a PowerShell literal.
            script = ("$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';"
                      "$p=@(Get-CimInstance Win32_Process | Where-Object {"
                      "$_.Name -match '^(launcher|OverField-Win64-Shipping)\\.exe$'});"
                      "foreach($x in $p){"
                      "Write-Output ($x.ProcessId.ToString() + [char]9 + $x.Name + [char]9 + "
                      "[string]$x.ExecutablePath)};"
                      "Write-Output 'SCAN-END'")
            encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
            try:
                result = subprocess.run([powershell, '-NoProfile', '-NonInteractive',
                                         '-EncodedCommand', encoded], capture_output=True,
                                        timeout=30, check=True)
                lines = result.stdout.decode('utf-8-sig', 'replace').splitlines()
            except (OSError, subprocess.SubprocessError, UnicodeError):
                lines = []
            if any(line.strip() == 'SCAN-END' for line in lines):
                found = []
                for line in lines:
                    fields = line.split('\t')
                    if len(fields) != 3 or not fields[0].strip().isdigit():
                        continue
                    found.append((fields[1].strip(), fields[2].strip()))
                for name, executable in found:
                    if not executable:
                        # Path hidden (protected process). Only the uniquely named
                        # shipping binary is trusted without a path.
                        if name.lower() == 'overfield-win64-shipping.exe':
                            return True
                        continue
                    if not scope_forms or _scoped(executable, scope_forms):
                        return True
                return False
        # Fallback: tasklist cannot report the executable path, so it is only
        # trusted for the uniquely named shipping binary. A bare `launcher.exe`
        # is far too generic to act on without a path.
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
                if any(re.fullmatch(r'OverField-Win64-Shipping\.exe', row[0], re.IGNORECASE)
                       for row in rows):
                    return True
                # tasklist cannot report the executable path, so a bare
                # `launcher.exe` is never enough to claim the game is running --
                # and without a path the fallback cannot scope anything at all.
            except (OSError, subprocess.SubprocessError):
                pass
        raise InstallError('Cannot verify Windows processes; close the game and fix PowerShell/tasklist access')
    require(sys.platform.startswith('linux') and Path('/proc').is_dir(),
            'Process checking is supported on Windows, WSL, and Linux only')
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            command = (entry / 'cmdline').read_bytes()
        except FileNotFoundError:
            continue
        except PermissionError as error:
            raise InstallError('Cannot inspect process ' + entry.name) from error
        parts = [part for part in command.split(bytes([0])) if part]
        names = [part.rsplit(b'/', 1)[-1].decode('utf-8', 'replace').lower()
                 for part in parts]
        if not any(name in GAME_PROCESS_NAMES for name in names):
            continue
        if not scope_forms:
            return True
        executable = parts[0].decode('utf-8', 'replace') if parts and parts[0].startswith(b'/') else ''
        if _scoped(executable, scope_forms):
            return True
    return False


class Installer:
    GAME_ROOT_MARKERS = ('launcher.exe', 'launcher_Data/data.unity3d',
                         'launcher_Data/yoo/DefaultPackage/ManifestFiles/PackageManifest_DefaultPackage.version')

    def __init__(self, game, package=None):
        self.game = Path(game).resolve()
        self.package = Path(package or Path(__file__).resolve().parent).resolve()
        require(self.game.is_dir(), 'Game root does not exist: ' + str(self.game))
        for marker in self.GAME_ROOT_MARKERS:
            candidate = self.game / marker
            self.contained(candidate)
            require(candidate.is_file(),
                    'Not an OverField game root (missing %s): %s' % (marker, self.game))
        self.manifest_dir = self.game / PACKAGE / 'ManifestFiles'
        self.version_path = self.manifest_dir / 'PackageManifest_DefaultPackage.version'
        self.cache_root = self.game / PACKAGE / 'CacheFiles'
        self.flat_root = self.game / 'launcher_Data/StreamingAssets/yoo/DefaultPackage'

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
        if payload.get('mode') == 'inplace':
            return self.load_inplace_payload(payload, entries)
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
            require(path.is_file(),
                    'Missing payload bundle: %s. This is an installer-only copy: '
                    'the patch folder must also contain its bundles/ directory. '
                    'Extract the full zip (or the 7z package), not the small '
                    'installer zip.' % filename)
            identity = file_identity(path)
            require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                    and identity['sha256'] == entry['sha256'],
                    'Payload hash/size/CRC mismatch: ' + filename)
            require(target['hash'] not in hashes or hashes[target['hash']] == identity,
                    'Conflicting content-addressed payloads')
            hashes[target['hash']] = identity
        return payload

    def load_inplace_payload(self, payload, entries):
        """Validate an in-place payload: bundle files only, no manifest writes.

        Entry: {name, file, sha256, size}. The bundle file is written over the
        file the ACTIVE vanilla record for `name` resolves to (flat
        StreamingAssets first, then CacheFiles). The manifest is never touched,
        so the launcher's resource verification always sees the vanilla triplet.
        """
        names, hashes = set(), {}
        for entry in entries:
            require(isinstance(entry, dict) and all(key in entry for key in ('name', 'file', 'sha256')),
                    'Invalid in-place payload entry')
            name = entry['name']
            require(isinstance(name, str) and name.endswith('.bundle'), 'Invalid in-place bundle name')
            require(name not in names, 'Duplicate payload bundle name')
            names.add(name)
            filename = entry['file']
            require(isinstance(filename, str) and '\\' not in filename and ':' not in filename,
                    'Invalid payload path')
            relative = PurePosixPath(filename)
            require(not relative.is_absolute() and '..' not in relative.parts
                    and len(relative.parts) == 2 and relative.parts[0] == 'bundles',
                    'Invalid payload bundle path')
            path = self.contained(self.package / filename, self.package)
            require(path.is_file(),
                    'Missing payload bundle: %s. This is an installer-only copy: '
                    'the patch folder must also contain its bundles/ directory. '
                    'Extract the full zip (or the 7z package), not the small '
                    'installer zip.' % filename)
            identity = file_identity(path)
            require(isinstance(entry['sha256'], str)
                    and re.fullmatch('[0-9a-f]{64}', entry['sha256'])
                    and identity['sha256'] == entry['sha256'],
                    'Payload hash mismatch: ' + filename)
            if 'size' in entry:
                require(identity['size'] == entry['size'], 'Payload size mismatch: ' + filename)
            require(identity['hash'] not in hashes, 'Duplicate payload bundle content')
            hashes[identity['hash']] = identity
        return payload

    def inplace_destination(self, record):
        """File the vanilla record resolves to: flat StreamingAssets, else cache."""
        flat = self.contained(self.game / 'launcher_Data/StreamingAssets/yoo/DefaultPackage'
                              / (record['hash'] + '.bundle'))
        if flat.is_file():
            return flat, 'flat'
        data, _info = self.cache_paths(record)
        if data.is_file():
            return data, 'cache'
        return None, 'missing'

    def plan_inplace(self):
        payload = self.load_payload()
        active = self.read_active(sync_server=False)
        current = {r['name']: r for r in active['document']['bundles']}
        pending = 0
        total = len(payload['bundles'])
        for index, entry in enumerate(payload['bundles'], 1):
            progress(index, total, 'checking bundles')
            require(entry['name'] in current, 'Missing manifest bundle: ' + entry['name'])
            destination, _kind = self.inplace_destination(current[entry['name']])
            require(destination is not None,
                    'Bundle not on disk (flat or cache): ' + entry['name'])
            source = self.package / entry['file']
            if not destination.is_file() or file_identity(destination)['sha256'] != entry['sha256']:
                pending += 1
        return payload, active, pending

    def backup_inplace(self, active):
        """Save the ORIGINAL bundle files (and cache __info) before overwriting them."""
        directory = self.contained(self.game / 'PatchBackups' / 'unmodified')
        directory.mkdir(parents=True, exist_ok=True)
        state_path = directory / 'state.json'
        if state_path.is_file():
            try:
                existing = read_json(state_path)
            except (OSError, ValueError):
                existing = None
            require(isinstance(existing, dict) and existing.get('mode') == 'inplace'
                    and Path(existing.get('game', '')).resolve() == self.game,
                    'PatchBackups\\unmodified already holds a different backup; move it away first')
            return directory, 'existing backup kept (originals already saved)'
        current = {r['name']: r for r in active['document']['bundles']}
        files = {}
        backup_payload = self.load_payload()['bundles']
        for index, entry in enumerate(backup_payload, 1):
            progress(index, len(backup_payload), 'backing up originals')
            destination, kind = self.inplace_destination(current[entry['name']])
            data = destination.read_bytes()
            name = 'files/%03d_%s' % (len(files), destination.name)
            self.atomic_bytes(directory / name, data)
            item = {'path': str(destination), 'kind': kind, 'file': name,
                    'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}
            info_path = destination.parent / '__info'
            if kind == 'cache' and info_path.is_file():
                info_name = 'files/%03d_%s.__info' % (len(files), destination.name)
                info_raw = info_path.read_bytes()
                self.atomic_bytes(directory / info_name, info_raw)
                item['info_file'] = info_name
                item['info_sha256'] = hashlib.sha256(info_raw).hexdigest()
            files[entry['name']] = item
        state = {'format': 1, 'mode': 'inplace', 'revision': active['document']['revision'],
                 'game': str(self.game), 'patch_version': self.load_payload().get('patch_version'),
                 'files': files}
        self.atomic_bytes(state_path, (json.dumps(state, indent=2) + '\n').encode())
        return directory, 'written to PatchBackups\\unmodified'

    def restore_inplace(self, directory):
        state = read_json(directory / 'state.json')
        require(isinstance(state, dict) and state.get('format') == 1 and state.get('mode') == 'inplace'
                and Path(state.get('game', '')).resolve() == self.game,
                'Backup is not for this installation')
        files = state.get('files')
        require(isinstance(files, dict) and files, 'Backup holds no bundle files')
        # 1) validate EVERYTHING before writing a single byte
        saved, saved_info = {}, {}
        for index, (name, item) in enumerate(files.items(), 1):
            progress(index, len(files), 'verifying backup')
            data = self.contained(directory / item['file'], directory).read_bytes()
            require(hashlib.sha256(data).hexdigest() == item['sha256'],
                    'Backup checksum mismatch: ' + name)
            saved[name] = data
            if item.get('info_file'):
                info_raw = self.contained(directory / item['info_file'], directory).read_bytes()
                require(hashlib.sha256(info_raw).hexdigest() == item['info_sha256'],
                        'Backup __info checksum mismatch: ' + name)
                saved_info[name] = info_raw
        # 2) snapshot what is on disk now; 3) write, and undo everything on any failure
        undo = []
        for name, item in files.items():
            destination = self.contained(Path(item['path']), self.game)
            info_path = destination.parent / '__info'
            undo.append((destination, destination.read_bytes() if destination.is_file() else None,
                         info_path, info_path.read_bytes() if name in saved_info and info_path.is_file() else None))
        restored = 0
        try:
            for index, (name, item) in enumerate(files.items(), 1):
                progress(index, len(files), 'restoring originals')
                destination = self.contained(Path(item['path']), self.game)
                self.atomic_bytes(destination, saved[name])
                if name in saved_info:
                    self.atomic_bytes(destination.parent / '__info', saved_info[name])
                restored += 1
        except BaseException:
            for destination, old_data, info_path, old_info in reversed(undo):
                try:
                    if old_data is not None:
                        self.atomic_bytes(destination, old_data)
                    if old_info is not None:
                        self.atomic_bytes(info_path, old_info)
                except OSError:
                    pass
            raise
        return {'status': 'restored', 'mode': 'inplace', 'backup': str(directory),
                'bundles_restored': restored, 'caches': 'preserved'}

    def apply_inplace(self):
        require(not game_running(self.game), 'Game is running; close launcher.exe/OverField before applying')
        with self.write_lock():
            payload, active, pending = self.plan_inplace()
            current = {r['name']: r for r in active['document']['bundles']}
            if pending:
                directory, backup_status = self.backup_inplace(active)
            else:
                directory = self.contained(self.game / 'PatchBackups' / 'unmodified')
                backup_status = 'skipped - patch already installed, original backup left untouched'
            written = []
            for index, entry in enumerate(payload['bundles'], 1):
                progress(index, len(payload['bundles']), 'writing bundles')
                record = current[entry['name']]
                destination, kind = self.inplace_destination(record)
                source = self.package / entry['file']
                data = source.read_bytes()
                require(hashlib.sha256(data).hexdigest() == entry['sha256'],
                        'Payload changed while copying: ' + entry['file'])
                self.atomic_bytes(destination, data)
                if kind == 'cache':
                    self.atomic_bytes(destination.parent / '__info', cache_info({
                        'crc': struct.pack('<I', zlib.crc32(data) & 0xffffffff).hex(),
                        'size': len(data)}))
                written.append(entry['name'])
            return {'status': 'installed', 'mode': 'inplace',
                    'revision': active['document']['revision'],
                    'changed_records': 0, 'bundles_written': len(written),
                    'backup': str(directory), 'backup_status': backup_status,
                    'was_already_installed': pending == 0}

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

    def read_active(self, sync_server=False):
        """Read the active manifest triplet. Offline by design.

        `sync_server` is accepted for call compatibility and ignored: the installer
        never contacts the game server. A read-only check therefore cannot move the
        resource pointer or change the data it is reporting on.
        """
        self.contained(self.version_path)
        version_bytes = self.version_path.read_bytes()
        revision = version_bytes.decode('ascii').strip()
        require(revision in SUPPORTED_REVISIONS, 'Incompatible active revision: ' + revision)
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
                'version': version_bytes, 'path': path, 'hash_path': hash_path,
                'server_revision': None}

    def shipped_record(self, entry):
        """Record identity the patch actually writes: `shipped` block or target record."""
        if entry.get('installed_record'):
            return entry['installed_record']
        shipped = entry.get('shipped')
        if not shipped:
            return entry['target_record']
        record = copy.deepcopy(entry['target_record'])
        record.update({key: shipped[key] for key in ('hash', 'size', 'crc', 'unity_crc')})
        return record

    def cache_paths(self, target):
        directory = self.contained(self.cache_root / target['hash'][:2] / target['hash'])
        return self.contained(directory / '__data'), self.contained(directory / '__info')

    def cache_state(self, entry):
        """Three-way cache truth for one payload entry, without writing anything.

        'patched'  - CacheFiles __data (+__info) exists and hashes to the
                     shipped identity the patch writes.
        'original' - no patched cache entry, but the source bundle resolves on
                     disk (flat StreamingAssets or an original cache entry),
                     so the game can load the unpatched bundle.
        'missing'  - neither: the record points at bytes the client does not
                     have. An 'installed' verdict must never be reported then.
        """
        target = self.shipped_record(entry)
        data, info = self.cache_paths(target)
        if data.is_file() and info.is_file():
            identity = file_identity(data)
            if (all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                    and identity['sha256'] == entry['sha256']
                    and info.read_bytes() == cache_info(target)):
                return 'patched'
            return 'missing'
        source = entry['source_record']
        flat = self.contained(self.flat_root / (source['hash'] + '.bundle'))
        if flat.is_file() and file_identity(flat)['hash'] == source['hash']:
            return 'original'
        sdata, _info = self.cache_paths(source)
        if sdata.is_file() and file_identity(sdata)['hash'] == source['hash']:
            return 'original'
        return 'missing'

    def verify_cache(self, entry):
        target = self.shipped_record(entry)
        data, info = self.cache_paths(target)
        require(data.is_file() and info.is_file(), 'Missing installed cache: ' + target['name'])
        identity = file_identity(data)
        require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                and identity['sha256'] == entry['sha256'], 'Installed cache content mismatch')
        require(info.read_bytes() == cache_info(target), 'Installed cache __info mismatch')

    def plan(self, sync_server=False):
        payload = self.load_payload()
        active = self.read_active(sync_server=sync_server)
        document = copy.deepcopy(active['document'])
        by_name = {record['name']: index for index, record in enumerate(document['bundles'])}
        pending = 0
        cache_pending = 0
        for entry in payload['bundles']:
            source, target = entry['source_record'], entry['target_record']
            require(source['name'] in by_name, 'Missing manifest bundle: ' + source['name'])
            index = by_name[source['name']]
            current = document['bundles'][index]
            shipped = entry.get('shipped')
            if shipped:
                # Revision-aware path: keep the active record's own fields (deps, tags,
                # flags) and swap in the identity of the bundle we ship. Whatever revision
                # the server serves can then be patched without a hardcoded record.
                # The active record itself is still validated first: it must be a
                # recognised state (unpatched source, this patch already written, or
                # a record the payload explicitly accepts/knows). An alien record is
                # rejected instead of being silently swapped.
                accepted = list(entry.get('accepted_records', []))
                accepted.extend(entry.get('known_records', {}).values())
                shipped_identity = all(current.get(key) == shipped[key]
                                         for key in ('hash', 'crc', 'size', 'unity_crc'))
                require(current == source or current == target or current in accepted
                        or shipped_identity,
                        'Incompatible full source record: ' + source['name'])
                patched = copy.deepcopy(current)
                patched.update({key: shipped[key] for key in ('hash', 'size', 'crc', 'unity_crc')})
            else:
                shipped = None
                patched = copy.deepcopy(target)
                accepted = list(entry.get('accepted_records', []))
                accepted.extend(entry.get('known_records', {}).values())
                require(current == source or current == target or current in accepted,
                        'Incompatible full source record: ' + source['name'])
            entry['installed_record'] = patched
            if current != patched:
                pending += 1
                document['bundles'][index] = copy.deepcopy(patched)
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
        """Read-only classification of what is installed right now, per bundle.

        Pure read: never writes, never talks to the server. A bundle only
        counts as this patch when BOTH its manifest record matches the
        shipped identity AND its CacheFiles entry hashes to those bytes;
        a record match with a missing/corrupt cache is reported as 'mixed',
        never as installed.
        """
        payload = self.load_payload()
        active = self.read_active(sync_server=False)
        self_language = payload.get('language', 'en')
        require(self_language in LANGUAGES, 'Unsupported payload language: ' + str(self_language))
        current = {r['name']: r for r in active['document']['bundles']}
        counts = {'original': 0, 'unknown': 0}
        for code in LANGUAGES:
            counts[code] = 0
        counts['cache_patched'] = 0
        counts['cache_original'] = 0
        counts['cache_missing'] = 0
        unknown = []
        matched = []
        cache_bad = []
        for index, entry in enumerate(payload['bundles'], 1):
            progress(index, len(payload['bundles']), 'reading patch state')
            name = entry['source_record']['name']
            target = self.shipped_record(entry)
            cache = self.cache_state(entry)
            counts['cache_' + cache] += 1
            record = current.get(name)
            known = entry.get('known_records', {})
            if record is None:
                counts['unknown'] += 1
                unknown.append(name)
                continue
            labels = set()
            if record == entry['target_record'] or (
                    entry.get('shipped') and all(record.get(key) == entry['shipped'][key]
                                                  for key in ('hash', 'crc', 'size',
                                                              'unity_crc'))):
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
            # The game loads bytes, not records: a patched record whose cache
            # entry is missing/corrupt must not read as installed.
            if self_language in labels and cache != 'patched':
                cache_bad.append(name)
            if 'original' in labels and cache == 'missing':
                cache_bad.append(name)
        total = len(payload['bundles'])
        if counts['unknown'] or len(matched) != total:
            verdict = 'unknown-patch'
        elif cache_bad:
            verdict = 'mixed'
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
                'unrecognised_bundles': unknown,
                'cache_inconsistent_bundles': cache_bad}

    def check(self):
        if read_json(self.package / 'payload.json').get('mode') == 'inplace':
            payload, active, pending = self.plan_inplace()
            return {'status': 'already-installed' if pending == 0 else 'ready',
                    'mode': 'inplace', 'pending': pending, 'cache_pending': 0,
                    'revision': active['document']['revision'],
                    'server_revision': active.get('server_revision'),
                    'game_folder': str(self.game),
                    'bundles_total': len(payload['bundles'])}
        payload, active, _, pending, cache_pending = self.plan(sync_server=False)
        state = self.current_state()
        return {'status': 'already-installed' if pending == cache_pending == 0 else 'ready',
                'pending': pending, 'cache_pending': cache_pending,
                'revision': active['document']['revision'],
                'server_revision': active.get('server_revision'),
                'game_folder': str(self.game),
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
        """Always (re)write the cache entry for this bundle: force-overwrite semantics."""
        target = self.shipped_record(entry)
        data_path, info_path = self.cache_paths(target)
        source = self.package / entry['file']
        require(source.is_file(), 'Missing payload bundle: ' + str(source))
        identity = file_identity(source)
        require(all(identity[key] == target[key] for key in ('hash', 'crc', 'size'))
                and identity['sha256'] == entry['sha256'],
                'Payload bundle identity mismatch: ' + str(source))
        data_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix='.englishpatch-', dir=data_path.parent)
        try:
            with os.fdopen(descriptor, 'wb') as destination:
                with source.open('rb') as stream:
                    shutil.copyfileobj(stream, destination, 1024 * 1024)
                destination.flush()
                os.fsync(destination.fileno())
            os.replace(temporary, data_path)   # overwrite whatever was there
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        self.atomic_bytes(info_path, cache_info(target))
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
        pristine = directory / 'state.json'
        if pristine.is_file():
            # PatchBackups\unmodified already holds the ORIGINAL unpatched triplet:
            # keep it pristine instead of overwriting it with a patched manifest, so
            # restore always returns to the unmodified Chinese client.
            return directory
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
        require(not game_running(self.game), 'Game is running; close launcher.exe/OverField before writing')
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
        require(not game_running(self.game), 'Game is running; close launcher.exe/OverField before applying')
        with self.write_lock():
            payload, active, installed, pending, cache_pending = self.plan(sync_server=True)
            # Force mode: always rewrite every bundle + record. An existing install of this
            # (or another language) patch is overwritten, never skipped.
            # Backup rule: create PatchBackups\unmodified ONLY when this apply is actually
            # changing something (pending/cache work). If the patch is already fully
            # installed, skip the backup step entirely, so the pristine unmodified
            # triplet on disk can never be overwritten with a patched manifest.
            already_installed = (pending == 0 and cache_pending == 0)
            if already_installed:
                directory = self.contained(self.game / 'PatchBackups' / 'unmodified')
                backup_status = 'skipped - patch already installed, original backup left untouched'
            else:
                directory = self.backup(active, installed)
                backup_status = 'written to PatchBackups\\unmodified'
            for index, entry in enumerate(payload['bundles'], 1):
                progress(index, len(payload['bundles']), 'staging caches')
                self.stage_cache(entry)

            def verify():
                current = self.read_active(sync_server=True)
                require(current['raw'] == installed and current['version'] == active['version'],
                        'Installed manifest verification failed')
                for index, entry in enumerate(payload['bundles'], 1):
                    progress(index, len(payload['bundles']), 'verifying caches')
                    self.verify_cache(entry)

            self.commit(active, installed, digest(installed).encode('ascii'), active['version'], verify)
            return {'status': 'installed', 'revision': active['document']['revision'],
                    'changed_records': len(payload['bundles']), 'overwrote': True,
                    'backup': str(directory), 'backup_status': backup_status,
                    'was_already_installed': already_installed}

    def restore(self, directory):
        require(not game_running(self.game), 'Game is running; close launcher.exe/OverField before restoring')
        with self.write_lock():
            directory = Path(directory).resolve()
            require(directory.is_dir(), 'Backup directory does not exist')
            if not (directory / 'state.json').is_file() and (directory / 'unmodified/state.json').is_file():
                directory = (directory / 'unmodified').resolve()
            try:
                saved_state = read_json(directory / 'state.json')
            except (OSError, ValueError):
                saved_state = None
            kind = saved_state.get('mode') if isinstance(saved_state, dict) else None
            if kind == 'inplace':
                return self.restore_inplace(directory)
            state = read_json(directory / 'state.json')
            require(isinstance(state, dict) and state.get('format') == 1 and state.get('revision') in SUPPORTED_REVISIONS
                    and Path(state.get('game', '')).resolve() == self.game,
                    'Backup is not for this installation/revision')
            active = self.read_active(sync_server=True)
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
                restored = self.read_active(sync_server=True)
                require(self.identity_triplet(restored['raw'], restored['hash'], restored['version'])
                        == original_identity, 'Restored manifest verification failed')

            self.commit(active, originals['manifest'], originals['hash'], originals['version'], verify)
            return {'status': 'restored', 'backup': str(directory), 'caches': 'preserved'}


def render_human(installer, result, action, mode='check'):
    """Column report for the console (ASCII only) - the install.cmd interface."""
    payload = installer.load_payload()
    language = LANGUAGES.get(payload.get('language', 'en'), 'English')
    width = 67
    rows = []
    rows.append(('Game folder', str(installer.game)))
    installed = result.get('installed')
    if installed:
        verdict = installed['verdict']
        rows.append(('Installed Patch', '%s patch / %s' % (
            language.lower(),
            'installed' if verdict.endswith('-patch-installed') else verdict)))
    rows.append(('Patch', '%s Patch %s' % (
        LANG_LABEL.get(payload.get('language', 'en'), 'English'),
        payload.get('patch_version', ''))))
    rows.append(('Targets revision', str(payload.get('revision', ''))))
    active = result.get('revision')
    if active:
        rows.append(('Active revision', str(active)))
    if result.get('mode') == 'inplace':
        if 'bundles_written' in result:
            rows.append(('Bundles', '%d bundle files overwritten in place (manifest untouched)'
                         % result['bundles_written']))
        else:
            rows.append(('Bundles', '%d of %d files need overwriting (manifest untouched)'
                         % (result.get('pending', 0), result.get('bundles_total', 0))))
    elif installed:
        counts = installed['counts']
        rows.append(('State', '%s (%d of %d bundles)' % (
            VERDICTS.get(installed['verdict'], installed['verdict']),
            sum(counts[code] for code in LANGUAGES), installed['bundles_total'])))
        rows.append(('Pending', '%d bundle records to write, %d cached bundles to refresh'
                     % (result.get('pending', 0), result.get('cache_pending', 0))))
    if result.get('changed_records') is not None and result.get('bundles_written') is None:
        rows.append(('Applied', '%d bundle records written' % result['changed_records']))
    elif result.get('bundles_written') is not None:
        rows.append(('Applied', '%d bundle files written' % result['bundles_written']))
    if result.get('bundles_restored') is not None:
        rows.append(('Restored', '%d bundle files back to their original content'
                     % result['bundles_restored']))
    if result.get('caches'):
        rows.append(('Caches', 'preserved - no cache files were deleted'))
    if result.get('backup'):
        rows.append(('Backups folder', str(result['backup'])))
    if result.get('backup_status'):
        rows.append(('Backup status', str(result['backup_status'])))
    rows.append(('Action', action))

    if mode == 'restore':
        header = '======================== Backup Status ============================'
        width = 67
        rows.insert(0, ('Backups folder', str(installer.game / 'PatchBackups' / 'unmodified')))
        if result.get('backup'):
            rows = [row for row in rows if row[0] != 'Backups folder']
            rows.insert(1, ('Backups folder', str(result['backup'])))
    elif mode == 'apply':
        header = ('PATCHING SUCCESS : OverField-%s-Patch-%s'
                  % ('En' if payload.get('language', 'en') == 'en' else payload.get('language', 'en').title(),
                     payload.get('patch_version', '')))
        width = 67
    else:
        header = '========= Checking patch state against this OverField install ========='
    pad = max(len(label) for label, _ in rows)
    lines = [header]
    for label, value in rows:
        lines.append('%s : %s' % (label.ljust(pad), value))
    lines.append('=' * width)
    lines.append('PROJECT BY KurokaYuzu')
    lines.append('FOR OUR BEST GAME, OVERFIELD ALWAYS IN OUR LOVE')
    lines.append('-' * width)
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', type=Path, help='OverField installation root')
    parser.add_argument('--human', action='store_true',
                        help='compact column report instead of JSON (used by install.cmd)')
    parser.add_argument('--progress', action='store_true',
                        help='draw an updating [ 50%%]############### progress bar on stderr')
    parser.add_argument('--process-state', action='store_true',
                        help='probe only: exit 0 when OverField is closed, 1 when running, '
                             '2 when the probe itself failed (used by install.cmd)')
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument('--check', action='store_true', help='Read-only validation (default)')
    actions.add_argument('--apply', action='store_true', help='Install after backing up the manifest')
    actions.add_argument('--restore', metavar='BACKUP_DIR', type=Path, help='Restore an installer backup')
    args = parser.parse_args(argv)
    if args.process_state:
        # Probe-only mode: no game path, no writes. Distinct exit codes so the
        # batch wrapper can tell "game closed" apart from "probe unavailable".
        try:
            return 1 if game_running(args.game) else 0
        except (InstallError, OSError, ValueError) as error:
            print('ERROR: ' + str(error), file=sys.stderr)
            return 2
    if not args.game:
        parser.error('the following arguments are required: --game')
    if args.progress:
        global PROGRESS_ENABLED
        PROGRESS_ENABLED = True
    try:
        installer = Installer(args.game)
        inplace = read_json(installer.package / 'payload.json').get('mode') == 'inplace'
        result = installer.restore(args.restore) if args.restore else (
            (installer.apply_inplace() if inplace else installer.apply())
            if args.apply else installer.check())
        if args.human:
            if args.restore:
                action = 'the client is back to its unmodified state'
            elif result.get('status') == 'already-installed' or not args.apply:
                action = ('nothing to do - this patch is already installed'
                          if result.get('status') == 'already-installed'
                          else 'run install.cmd again and choose 1 to apply the patch')
            else:
                action = 'the patch is installed (overwritten) - choose 2 in install.cmd to restore'
            mode = 'restore' if args.restore else ('apply' if args.apply else 'check')
            print(render_human(installer, result, action, mode))
            return 0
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
