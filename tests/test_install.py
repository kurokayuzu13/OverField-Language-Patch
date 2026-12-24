"""Synthetic installer integration tests; never access a real game."""
import copy
import contextlib
import io
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import manifest

REVISION = '2026-12-04-03-00-00'

# The patch under test and the other locale whose state the report must recognise.
TEST_LANGUAGE = 'en'
OTHER_LANGUAGE = 'ja'


def md5(data):
    return hashlib.md5(data).hexdigest()


def record(name, data):
    return {'name': name, 'unity_crc': 123, 'hash': md5(data),
            'crc': struct.pack('<I', zlib.crc32(data)).hex(), 'size': len(data),
            'encrypted': 0, 'tags': ['fixture'], 'deps': []}


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.game, self.package = self.root / 'game', self.root / 'patch'
        self.package.mkdir()
        self.manifest_dir = self.game / 'launcher_Data/yoo/DefaultPackage/ManifestFiles'
        self.manifest_dir.mkdir(parents=True)
        self.cache = self.manifest_dir.parent / 'CacheFiles'
        # the fixture never talks to the real server, so the auto version sync is off
        (self.game / '.ofp-no-server-sync').touch()
        self.version_path = self.manifest_dir / 'PackageManifest_DefaultPackage.version'
        self.version_path.write_bytes((REVISION + '\n').encode())
        self.manifest_path = self.manifest_dir / f'PackageManifest_DefaultPackage_{REVISION}.bytes'
        self.hash_path = self.manifest_path.with_suffix('.hash')
        self.old = b'original content'
        self.new = b'Japanese patched content'
        self.other_data = b'unrelated modification stays'
        self.source = record('target.bundle', self.old)
        self.target = record('target.bundle', self.new)
        self.other = record('unrelated.bundle', self.other_data)
        self.document = {'version': '2.0.0', 'flags': [1, 0, 1], 'style': 1,
                         'pipeline': 'BuiltinBuildPipeline', 'package': 'DefaultPackage',
                         'revision': REVISION,
                         'assets': [{'address': '中文', 'path': 'Assets/test.asset',
                                     'guid': 'abc', 'tags': ['kept'], 'bundle': 1}],
                         'bundles': [self.other, self.source]}
        # game-root markers the installer verifies before reading anything
        (self.game / 'launcher.exe').write_bytes(b'fixture launcher')
        data_file = self.game / 'launcher_Data' / 'data.unity3d'
        data_file.parent.mkdir(parents=True, exist_ok=True)
        data_file.write_bytes(b'fixture player data')
        # flat originals the cache_state() original branch looks for
        self.flat = self.game / 'launcher_Data/StreamingAssets/yoo/DefaultPackage'
        self.flat.mkdir(parents=True, exist_ok=True)
        (self.flat / (self.source['hash'] + '.bundle')).write_bytes(self.old)
        self.write_manifest(self.document)
        self.original = self.manifest_path.read_bytes()
        self.original_hash = self.hash_path.read_bytes()
        self.language = TEST_LANGUAGE
        self.payload = {'revision': REVISION, 'language': TEST_LANGUAGE, 'bundles': [{
            'source_record': self.source, 'target_record': self.target,
            'sha256': hashlib.sha256(self.new).hexdigest(),
            'file': 'bundles/' + self.target['hash'] + '.bundle'}]}
        self.bundle_path = self.package / self.payload['bundles'][0]['file']
        self.bundle_path.parent.mkdir()
        self.bundle_path.write_bytes(self.new)
        self.save_payload()

    def test_human_report_is_column_output(self):
        installer = self.installer()
        with mock.patch.object(self.module, 'Installer', return_value=installer):
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = self.module.main(['--game', str(self.game), '--check', '--human'])
        out = buffer.getvalue()
        self.assertEqual(code, 0)
        for token in ('Game folder', 'Active revision', 'Pending', 'Action'):
            self.assertIn(token, out)
        self.assertNotIn('{', out)

    def test_json_report_still_default(self):
        installer = self.installer()
        with mock.patch.object(self.module, 'Installer', return_value=installer):
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                self.module.main(['--game', str(self.game), '--check'])
        report = json.loads(buffer.getvalue())
        self.assertIn('revision', report)
        self.assertIn('status', report)

    def write_manifest(self, document):
        raw = manifest.serialize(document)
        self.manifest_path.write_bytes(raw)
        self.hash_path.write_text(md5(raw) + '\n', encoding='ascii')

    def save_payload(self):
        (self.package / 'payload.json').write_text(json.dumps(self.payload), encoding='utf-8')

    def installer(self):
        path = ROOT / 'install.py'
        self.assertTrue(path.is_file(), 'portable installer has not been implemented')
        spec = importlib.util.spec_from_file_location('patch_installer', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(module, 'game_running', return_value=False).start()
        self.module = module
        return module.Installer(self.game, self.package)

    def tree(self):
        return {str(p.relative_to(self.game)): p.read_bytes()
                for p in self.game.rglob('*') if p.is_file()}

    def test_check_is_read_only(self):
        installer = self.installer()
        before = self.tree()
        result = installer.check()
        self.assertEqual(result['status'], 'ready')
        self.assertEqual(result['pending'], 1)
        self.assertEqual(self.tree(), before)

    def test_apply_restore_preserves_other_record_assets_version_and_old_cache(self):
        installer = self.installer()
        old_cache = self.cache / self.source['hash'][:2] / self.source['hash']
        old_cache.mkdir(parents=True)
        (old_cache / '__data').write_bytes(self.old)
        result = installer.apply()
        self.assertEqual(result['status'], 'installed')
        self.assertTrue(Path(result['backup']).is_dir())
        installed = manifest.parse(self.manifest_path.read_bytes())
        self.assertEqual(installed['bundles'], [self.other, self.target])
        self.assertEqual(installed['assets'], self.document['assets'])
        self.assertEqual(self.version_path.read_bytes(), (REVISION + '\n').encode())
        self.assertEqual(self.hash_path.read_text(), md5(self.manifest_path.read_bytes()))
        new_cache = self.cache / self.target['hash'][:2] / self.target['hash']
        self.assertEqual((new_cache / '__data').read_bytes(), self.new)
        self.assertEqual((new_cache / '__info').read_bytes(), b'\x08\x00' +
                         self.target['crc'].encode() + struct.pack('<I', len(self.new)) + b'\x00' * 4)
        self.assertEqual((old_cache / '__data').read_bytes(), self.old)
        self.assertEqual(installer.check()['status'], 'already-installed')
        installer.restore(Path(result['backup']))
        self.assertEqual(self.manifest_path.read_bytes(), self.original)
        self.assertEqual(self.hash_path.read_bytes(), self.original_hash)
        self.assertEqual((new_cache / '__data').read_bytes(), self.new)
        self.assertEqual((old_cache / '__data').read_bytes(), self.old)

    def test_already_applied_is_overwritten(self):
        installer = self.installer()
        installer.apply()
        before = self.tree()
        result = installer.apply()
        self.assertEqual(result['status'], 'installed')
        self.assertTrue(result.get('overwrote'))
        self.assertEqual(self.tree(), before)

    def test_corrupt_payload_and_metadata_rejected_without_game_changes(self):
        for field in ('data', 'sha256', 'hash', 'size', 'crc', 'missing'):
            with self.subTest(field=field):
                original_payload = copy.deepcopy(self.payload)
                if field == 'data':
                    self.bundle_path.write_bytes(b'corrupt')
                elif field == 'missing':
                    self.bundle_path.unlink()
                elif field == 'sha256':
                    self.payload['bundles'][0]['sha256'] = '0' * 64
                elif field == 'hash':
                    self.payload['bundles'][0]['target_record']['hash'] = '0' * 32
                elif field == 'size':
                    self.payload['bundles'][0]['target_record']['size'] += 1
                else:
                    self.payload['bundles'][0]['target_record']['crc'] = '00000000'
                self.save_payload()
                before = self.tree()
                installer = self.installer()
                with self.assertRaises(self.module.InstallError):
                    installer.check()
                with self.assertRaises(self.module.InstallError):
                    installer.apply()
                self.assertEqual(self.tree(), before)
                self.payload = original_payload
                self.bundle_path.write_bytes(self.new)
                self.save_payload()

    def test_manifest_hash_corruption_rejected(self):
        installer = self.installer()
        self.hash_path.write_text('0' * 32)
        before = self.tree()
        with self.assertRaisesRegex(self.module.InstallError, 'hash mismatch'):
            installer.apply()
        self.assertEqual(self.tree(), before)

    def test_nonlossless_manifest_rejected(self):
        installer = self.installer()
        serialize = self.module.manifest.serialize
        with mock.patch.object(self.module.manifest, 'serialize', side_effect=lambda doc: serialize(doc) + b'!'):
            with self.assertRaisesRegex(self.module.InstallError, 'roundtrip'):
                installer.check()

    def test_unknown_client_revision_is_refused(self):
        """A revision the payload was not built for is refused, not refitted.

        The adaptive refit was cancelled: one payload targets exactly one resource
        revision, so an unfamiliar client revision must fail loudly and change nothing.
        """
        import hashlib
        installer = self.installer()
        before = self.tree()
        self.version_path.write_text('2027-01-01-00-00-00')
        doc = manifest.parse(self.manifest_path.read_bytes())
        doc['revision'] = '2027-01-01-00-00-00'
        new_raw = manifest.serialize(doc)
        self.manifest_path.with_name(
            'PackageManifest_DefaultPackage_2027-01-01-00-00-00.bytes').write_bytes(new_raw)
        self.manifest_path.with_name(
            'PackageManifest_DefaultPackage_2027-01-01-00-00-00.hash').write_text(
            hashlib.md5(new_raw).hexdigest())
        before = self.tree()
        with self.assertRaisesRegex(self.module.InstallError, 'Incompatible active revision'):
            installer.read_active()
        with self.assertRaisesRegex(self.module.InstallError, 'Incompatible active revision'):
            installer.check()
        self.assertEqual(self.tree(), before)

    def test_full_source_record_not_just_hash_required(self):
        installer = self.installer()
        changed = copy.deepcopy(self.document)
        changed['bundles'][1]['tags'] = ['another-patch']
        self.write_manifest(changed)
        before = self.tree()
        with self.assertRaisesRegex(self.module.InstallError, 'full source record'):
            installer.apply()
        self.assertEqual(self.tree(), before)

    def test_accepted_alternate_record_allows_apply_over_other_patch(self):
        """An install carrying another patch's record is accepted via accepted_records."""
        installer = self.installer()
        other = record('target.bundle', b'other patch content')
        installed = copy.deepcopy(self.document)
        installed['bundles'][1] = copy.deepcopy(other)
        self.write_manifest(installed)
        payload = json.loads((self.package / 'payload.json').read_text(encoding='utf-8'))
        payload['bundles'][0]['accepted_records'] = [copy.deepcopy(other)]
        (self.package / 'payload.json').write_text(json.dumps(payload), encoding='utf-8')
        result = installer.check()
        self.assertEqual(result['revision'], REVISION)
        self.assertEqual(result['installed']['verdict'], 'unknown-patch')

    def test_unlisted_alternate_record_still_rejected(self):
        installer = self.installer()
        other = record('target.bundle', b'unlisted patch content')
        installed = copy.deepcopy(self.document)
        installed['bundles'][1] = copy.deepcopy(other)
        self.write_manifest(installed)
        before = self.tree()
        with self.assertRaisesRegex(self.module.InstallError, 'full source record'):
            installer.check()
        self.assertEqual(self.tree(), before)

    def test_check_reports_unknown_patch_state(self):
        installer = self.installer()
        alien = record('target.bundle', b'an entirely unknown patch')
        installed = copy.deepcopy(self.document)
        installed['bundles'][1] = copy.deepcopy(alien)
        self.write_manifest(installed)
        with self.assertRaisesRegex(self.module.InstallError, 'full source record'):
            installer.check()

    def test_check_reports_original_and_own_states(self):
        installer = self.installer()
        original = installer.check()
        self.assertEqual(original['installed']['verdict'], 'unmodified-chinese-client')
        installer.apply()
        patched = installer.check()
        self.assertEqual(patched['installed']['verdict'],
                         self.module.LANGUAGES[TEST_LANGUAGE] + '-patch-installed')
        self.assertEqual(patched['installed']['counts'][TEST_LANGUAGE], 1)

    def test_check_reports_english_patch_state(self):
        installer = self.installer()
        english = record('target.bundle', b'english patch content')
        installed = copy.deepcopy(self.document)
        installed['bundles'][1] = copy.deepcopy(english)
        self.write_manifest(installed)
        payload = json.loads((self.package / 'payload.json').read_text(encoding='utf-8'))
        payload['bundles'][0]['known_records'] = {OTHER_LANGUAGE: copy.deepcopy(english)}
        (self.package / 'payload.json').write_text(json.dumps(payload), encoding='utf-8')
        state = installer.current_state()
        self.assertEqual(state['verdict'],
                         self.module.LANGUAGES[OTHER_LANGUAGE] + '-patch-installed')
        self.assertEqual(state['counts'][OTHER_LANGUAGE], 1)

    def test_check_reports_korean_patch_state(self):
        installer = self.installer()
        korean = record('target.bundle', b'korean patch content')
        installed = copy.deepcopy(self.document)
        installed['bundles'][1] = copy.deepcopy(korean)
        self.write_manifest(installed)
        payload = json.loads((self.package / 'payload.json').read_text(encoding='utf-8'))
        payload['bundles'][0]['known_records'] = {'ko': copy.deepcopy(korean),
                                                  'en': copy.deepcopy(self.source)}
        (self.package / 'payload.json').write_text(json.dumps(payload), encoding='utf-8')
        state = installer.current_state()
        self.assertEqual(state['verdict'], 'korean-patch-installed')
        self.assertEqual(state['counts']['ko'], 1)

    def test_known_records_must_match_bundle_name(self):
        installer = self.installer()
        payload = json.loads((self.package / 'payload.json').read_text(encoding='utf-8'))
        alien = record('other.bundle', b'alien')
        payload['bundles'][0]['known_records'] = {'ko': alien}
        (self.package / 'payload.json').write_text(json.dumps(payload), encoding='utf-8')
        with self.assertRaisesRegex(self.module.InstallError, 'known_records name mismatch'):
            installer.check()

    def test_missing_bundle_rejected(self):
        installer = self.installer()
        changed = copy.deepcopy(self.document)
        changed['bundles'].pop()
        self.write_manifest(changed)
        with self.assertRaisesRegex(self.module.InstallError, 'Missing manifest bundle'):
            installer.check()

    def test_duplicate_bundle_name_rejected(self):
        installer = self.installer()
        changed = copy.deepcopy(self.document)
        changed['bundles'].append(copy.deepcopy(self.source))
        self.write_manifest(changed)
        with self.assertRaisesRegex(self.module.InstallError, 'Duplicate manifest'):
            installer.check()

    def test_partial_records_and_missing_target_cache_completed(self):
        installer = self.installer()
        document = copy.deepcopy(self.document)
        document['bundles'][1] = copy.deepcopy(self.target)
        source2, target2 = record('second', b'old2'), record('second', b'new2')
        document['bundles'].insert(0, source2)
        self.write_manifest(document)
        path = self.package / ('bundles/' + target2['hash'] + '.bundle')
        path.write_bytes(b'new2')
        self.payload['bundles'].append({'source_record': source2, 'target_record': target2,
                                       'file': 'bundles/' + path.name,
                                       'sha256': hashlib.sha256(b'new2').hexdigest()})
        self.save_payload()
        self.assertEqual(installer.check()['pending'], 1)
        installer.apply()
        installed = manifest.parse(self.manifest_path.read_bytes())
        self.assertEqual(installed['bundles'], [target2, self.other, self.target])
        self.assertEqual(installer.check()['status'], 'already-installed')

    def test_apply_restore_blocked_if_running(self):
        installer = self.installer()
        before = self.tree()
        with mock.patch.object(self.module, 'game_running', return_value=True):
            with self.assertRaisesRegex(self.module.InstallError, 'running'):
                installer.apply()
        self.assertEqual(self.tree(), before)
        result = installer.apply()
        before = self.tree()
        with mock.patch.object(self.module, 'game_running', return_value=True):
            with self.assertRaisesRegex(self.module.InstallError, 'running'):
                installer.restore(result['backup'])
        self.assertEqual(self.tree(), before)

    def test_process_rechecked_before_manifest_commit(self):
        installer = self.installer()
        with mock.patch.object(self.module, 'game_running', side_effect=[False, True]):
            with self.assertRaisesRegex(self.module.InstallError, 'running'):
                installer.apply()
        self.assertEqual(self.manifest_path.read_bytes(), self.original)
        self.assertEqual(self.hash_path.read_bytes(), self.original_hash)

    def test_restore_rejects_unrelated_later_changes(self):
        installer = self.installer()
        result = installer.apply()
        changed = manifest.parse(self.manifest_path.read_bytes())
        changed['bundles'][0]['tags'] = ['newer-patch']
        self.write_manifest(changed)
        before = self.tree()
        with self.assertRaisesRegex(self.module.InstallError, 'unrelated changes'):
            installer.restore(result['backup'])
        self.assertEqual(self.tree(), before)

    def test_restore_rejects_corrupt_backup(self):
        installer = self.installer()
        result = installer.apply()
        backup_manifest = Path(result['backup']) / self.manifest_path.name
        backup_manifest.write_bytes(b'corrupt')
        before = self.tree()
        with self.assertRaisesRegex(self.module.InstallError, 'Backup checksum'):
            installer.restore(result['backup'])
        self.assertEqual(self.tree(), before)

    def test_manifest_write_failure_rolls_back_triplet(self):
        installer = self.installer()
        real_atomic = installer.atomic_bytes
        failed = False

        def fail_hash_once(path, data):
            nonlocal failed
            if Path(path).resolve() == self.hash_path.resolve() and not failed:
                failed = True
                raise OSError('synthetic disk failure')
            return real_atomic(path, data)

        with mock.patch.object(installer, 'atomic_bytes', side_effect=fail_hash_once):
            with self.assertRaisesRegex(OSError, 'synthetic disk failure'):
                installer.apply()
        self.assertTrue(failed)
        self.assertEqual(self.manifest_path.read_bytes(), self.original)
        self.assertEqual(self.hash_path.read_bytes(), self.original_hash)
        self.assertEqual(self.version_path.read_bytes(), (REVISION + '\n').encode())
        self.assertEqual(installer.check()['pending'], 1)

    def test_post_commit_verification_failure_rolls_back(self):
        installer = self.installer()
        real_read = installer.read_active
        calls = 0

        def fail_post_commit(sync_server=False):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise self.module.InstallError('synthetic verification failure')
            return real_read(sync_server=sync_server)

        with mock.patch.object(installer, 'read_active', side_effect=fail_post_commit):
            with self.assertRaisesRegex(self.module.InstallError, 'verification failure'):
                installer.apply()
        self.assertEqual(self.manifest_path.read_bytes(), self.original)
        self.assertEqual(self.hash_path.read_bytes(), self.original_hash)

    def test_concurrent_manifest_change_not_overwritten(self):
        installer = self.installer()
        real_stage = installer.stage_cache
        changed_raw = None

        def change_after_staging(entry):
            nonlocal changed_raw
            real_stage(entry)
            changed = copy.deepcopy(self.document)
            changed['assets'][0]['address'] = 'updated externally'
            self.write_manifest(changed)
            changed_raw = self.manifest_path.read_bytes()

        with mock.patch.object(installer, 'stage_cache', side_effect=change_after_staging):
            with self.assertRaisesRegex(self.module.InstallError, 'changed during'):
                installer.apply()
        self.assertEqual(self.manifest_path.read_bytes(), changed_raw)

    def test_existing_corrupt_cache_is_overwritten(self):
        installer = self.installer()
        data, _ = installer.cache_paths(self.target)
        data.parent.mkdir(parents=True)
        data.write_bytes(b'previous bytes must survive')
        installer.apply()
        self.assertEqual(data.read_bytes(), self.new)
        self.assertNotEqual(self.manifest_path.read_bytes(), self.original)

    def test_existing_corrupt_cache_info_is_overwritten(self):
        installer = self.installer()
        data, info = installer.cache_paths(self.target)
        data.parent.mkdir(parents=True)
        data.write_bytes(self.new)
        info.write_bytes(b'old bad metadata')
        installer.apply()
        self.assertEqual(info.read_bytes(), self.module.cache_info(self.target))
        self.assertNotEqual(self.manifest_path.read_bytes(), self.original)

    def test_lock_blocks_second_writer(self):
        installer = self.installer()
        lock = self.game / '.EnglishPatchInstaller.lock'
        lock.write_text('another installer')
        before = self.tree()
        with self.assertRaisesRegex(self.module.InstallError, 'lock exists'):
            installer.apply()
        self.assertEqual(self.tree(), before)

    def test_path_traversal_rejected(self):
        installer = self.installer()
        self.payload['bundles'][0]['file'] = '../outside.bundle'
        self.save_payload()
        with self.assertRaisesRegex(self.module.InstallError, 'path'):
            installer.check()

    def test_cli_default_read_only_and_help(self):
        installer = self.installer()
        before = self.tree()
        with mock.patch.object(self.module, 'Installer', return_value=installer), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.module.main(['--game', str(self.game)]), 0)
        self.assertEqual(self.tree(), before)

    def test_manifest_rechecked_after_process_query(self):
        installer = self.installer()
        calls = 0
        changed_raw = None

        def process_query(*_args, **_kwargs):
            nonlocal calls, changed_raw
            calls += 1
            if calls == 2:
                changed = copy.deepcopy(self.document)
                changed['assets'][0]['address'] = 'change during process query'
                self.write_manifest(changed)
                changed_raw = self.manifest_path.read_bytes()
            return False

        with mock.patch.object(self.module, 'game_running', side_effect=process_query):
            with self.assertRaisesRegex(self.module.InstallError, 'changed during'):
                installer.apply()
        self.assertEqual(self.manifest_path.read_bytes(), changed_raw)

    def test_invalid_backup_state_rejected_cleanly(self):
        installer = self.installer()
        result = installer.apply()
        state_path = Path(result['backup']) / 'state.json'
        state_path.write_text('[]')
        with self.assertRaises(self.module.InstallError):
            installer.restore(result['backup'])
    def test_restore_write_failure_rolls_back_to_installed_state(self):
        installer = self.installer()
        result = installer.apply()
        installed_raw = self.manifest_path.read_bytes()
        installed_hash = self.hash_path.read_bytes()
        real_atomic = installer.atomic_bytes
        failed = False

        def fail_hash_once(path, data):
            nonlocal failed
            if Path(path).resolve() == self.hash_path.resolve() and not failed:
                failed = True
                raise OSError('synthetic restore failure')
            return real_atomic(path, data)

        with mock.patch.object(installer, 'atomic_bytes', side_effect=fail_hash_once):
            with self.assertRaisesRegex(OSError, 'restore failure'):
                installer.restore(result['backup'])
        self.assertEqual(self.manifest_path.read_bytes(), installed_raw)
        self.assertEqual(self.hash_path.read_bytes(), installed_hash)

    def test_restore_does_not_need_payload_files(self):
        installer = self.installer()
        result = installer.apply()
        self.bundle_path.unlink()
        (self.package / 'payload.json').unlink()
        installer.restore(result['backup'])
        self.assertEqual(self.manifest_path.read_bytes(), self.original)

    def test_payload_duplicate_name_rejected(self):
        installer = self.installer()
        self.payload['bundles'].append(copy.deepcopy(self.payload['bundles'][0]))
        self.save_payload()
        with self.assertRaisesRegex(self.module.InstallError, 'Duplicate payload'):
            installer.check()

    def test_truncated_manifest_rejected(self):
        installer = self.installer()
        self.manifest_path.write_bytes(self.original[:-1])
        self.hash_path.write_text(md5(self.original[:-1]))
        with self.assertRaisesRegex(ValueError, 'Truncated'):
            installer.check()

    def test_symlink_cache_escape_rejected(self):
        installer = self.installer()
        outside = self.root / 'outside'
        outside.mkdir()
        self.cache.parent.mkdir(parents=True, exist_ok=True)
        self.cache.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(self.module.InstallError, 'escapes'):
            installer.apply()
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(self.manifest_path.read_bytes(), self.original)

    def test_cli_default_real_subprocess_is_read_only(self):
        import subprocess
        # The package argument is intentionally internal; copy the two shipped
        # Python modules into our miniature package to exercise the real CLI.
        import shutil
        shutil.copyfile(ROOT / 'install.py', self.package / 'install.py')
        shutil.copyfile(ROOT / 'manifest.py', self.package / 'manifest.py')
        before = self.tree()
        result = subprocess.run([sys.executable, str(self.package / 'install.py'),
                                 '--game', str(self.game)], capture_output=True,
                                text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['status'], 'ready')
        self.assertEqual(self.tree(), before)
    def test_windows_tasklist_fallback_scopes_or_fails_closed(self):
        """The path-less fallback trusts the shipping binary and refuses the rest.

        tasklist reports process names but not executable paths, so a generic
        `launcher.exe` cannot be attributed to this install. Guessing "running"
        cancelled installs for a closed game; guessing "closed" risks writing into
        a live client. Neither is acceptable, so the probe fails closed instead.
        """
        spec = importlib.util.spec_from_file_location('process_installer', ROOT / 'install.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        import subprocess

        def probe(name):
            output = ('"%s","1234","Console","1","42 K"\r\n' % name).encode()
            completed = subprocess.CompletedProcess([], 0, stdout=output, stderr=b'')
            with mock.patch.object(module.os, 'name', 'nt'), \
                    mock.patch.object(module.sys, 'platform', 'win32'), \
                    mock.patch.object(module.shutil, 'which',
                                      side_effect=lambda exe: {'powershell.exe': None,
                                                               'tasklist.exe': 'tasklist.exe'}.get(exe)), \
                    mock.patch.object(module.subprocess, 'run', return_value=completed):
                return module.game_running()

        self.assertTrue(probe('OverField-Win64-Shipping.exe'))
        for ambiguous in ('launcher.exe', 'OverField.exe', 'explorer.exe'):
            with self.subTest(name=ambiguous):
                with self.assertRaises(module.InstallError):
                    probe(ambiguous)

    def test_game_running_is_scoped_to_the_game_folder(self):
        """An unrelated launcher.exe elsewhere must not read as this game running.

        The probe matches the bare process name and then checks the executable
        path, so a second launcher.exe on the machine cannot cancel the install.
        """
        spec = importlib.util.spec_from_file_location('scoped_installer', ROOT / 'install.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        game_root = self.game.resolve()
        unrelated = (self.root / 'other-game').resolve()
        unrelated.mkdir()
        own_exe = str(game_root / 'launcher.exe')
        other_exe = str(unrelated / 'launcher.exe')

        def run_with(executable):
            payload = ('1234\tlauncher.exe\t%s\r\nSCAN-END\r\n' % executable).encode('utf-8')
            completed = __import__('subprocess').CompletedProcess(
                [], 0, stdout=payload, stderr=b'')
            with mock.patch.object(module.os, 'name', 'nt'), \
                    mock.patch.object(module.sys, 'platform', 'win32'), \
                    mock.patch.object(module.shutil, 'which', return_value='powershell.exe'), \
                    mock.patch.object(module.subprocess, 'run', return_value=completed):
                return module.game_running(game_root)

        self.assertTrue(run_with(own_exe))
        self.assertFalse(run_with(other_exe))

    def test_process_state_probe_exit_codes(self):
        """--process-state is a probe: 0 closed, 1 running, 2 probe failure."""
        spec = importlib.util.spec_from_file_location('probe_installer', ROOT / 'install.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with mock.patch.object(module, 'game_running', return_value=False):
            self.assertEqual(module.main(['--process-state']), 0)
        with mock.patch.object(module, 'game_running', return_value=True):
            self.assertEqual(module.main(['--process-state']), 1)
        with mock.patch.object(module, 'game_running',
                               side_effect=module.InstallError('no access')):
            self.assertEqual(module.main(['--process-state']), 2)

    def test_windows_process_query_failure_is_fail_closed(self):
        spec = importlib.util.spec_from_file_location('process_installer', ROOT / 'install.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        import subprocess
        output = subprocess.CompletedProcess([], 0, stdout=b'ERROR: access denied', stderr=b'')
        with mock.patch.object(module.os, 'name', 'nt'), mock.patch.object(module.sys, 'platform', 'win32'), \
                mock.patch.object(module.shutil, 'which', side_effect=[None, 'tasklist.exe']), \
                mock.patch.object(module.subprocess, 'run', return_value=output):
            with self.assertRaisesRegex(module.InstallError, 'process list'):
                module.game_running()

    def test_fake_game_root_rejected_before_any_read(self):
        """An empty placeholder dir named like a game must not read as a client."""
        fake = self.root / 'OverField'
        fake.mkdir()
        self.assertTrue(fake.is_dir())
        spec = importlib.util.spec_from_file_location('root_installer', ROOT / 'install.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with self.assertRaisesRegex(module.InstallError, 'Not an OverField game root'):
            module.Installer(fake, self.package)

    def test_check_never_moves_pointer_and_never_contacts_a_server(self):
        """--check is a pure read: no network, pointer untouched, no server code left."""
        installer = self.installer()
        before = self.tree()
        # the installer must not carry any server path at all
        self.assertFalse(hasattr(installer, 'query_server_revision'))
        self.assertFalse(hasattr(installer, 'ensure_server_revision'))
        self.assertFalse(hasattr(installer, 'download_manifest'))
        with mock.patch('urllib.request.urlopen', side_effect=AssertionError('network used')):
            result = installer.check()
        self.assertEqual(result['revision'], REVISION)
        self.assertIsNone(result['server_revision'])
        self.assertEqual(self.version_path.read_bytes(), (REVISION + '\n').encode())
        self.assertEqual(self.tree(), before)

    def test_patched_record_without_cache_reads_mixed_not_installed(self):
        """Manifest says patched but CacheFiles has no bytes: verdict mixed, never installed."""
        installer = self.installer()
        installed = copy.deepcopy(self.document)
        installed['bundles'][1] = copy.deepcopy(self.target)
        self.write_manifest(installed)
        # no cache entry for the target record at all
        state = installer.current_state()
        self.assertEqual(state['verdict'], 'mixed')
        self.assertEqual(state['cache_inconsistent_bundles'], ['target.bundle'])
        self.assertEqual(state['counts']['cache_patched'], 0)
        # staging the real bytes flips it to a clean installed verdict
        installer.apply()
        state = installer.current_state()
        self.assertEqual(state['verdict'],
                         self.module.LANGUAGES[TEST_LANGUAGE] + '-patch-installed')
        self.assertEqual(state['counts']['cache_patched'], 1)

    def test_shipped_entry_rejects_alien_record(self):
        """The shipped path must still refuse a record it does not recognise."""
        installer = self.installer()
        alien = record('target.bundle', b'alien shipped content')
        installed = copy.deepcopy(self.document)
        installed['bundles'][1] = copy.deepcopy(alien)
        self.write_manifest(installed)
        payload = json.loads((self.package / 'payload.json').read_text(encoding='utf-8'))
        payload['bundles'][0]['shipped'] = {
            'hash': self.target['hash'], 'size': self.target['size'],
            'crc': self.target['crc'], 'unity_crc': self.target['unity_crc']}
        (self.package / 'payload.json').write_text(json.dumps(payload), encoding='utf-8')
        before = self.tree()
        with self.assertRaisesRegex(self.module.InstallError, 'full source record'):
            installer.check()
        self.assertEqual(self.tree(), before)


if __name__ == '__main__':
    unittest.main()
