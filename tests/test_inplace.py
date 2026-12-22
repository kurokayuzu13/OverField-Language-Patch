"""In-place mode tests: backup before overwrite, restore from that backup.

Self-contained synthetic fixture; never touches a real game.
"""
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
NAME = 'assets_resbundle_ui_ui_root_activity_processed.bundle'


class InplaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.game, self.package = root / 'game', root / 'patch'
        self.package.mkdir()
        manifest_dir = self.game / 'launcher_Data/yoo/DefaultPackage/ManifestFiles'
        manifest_dir.mkdir(parents=True)
        (self.game / '.ofp-no-server-sync').touch()
        (self.game / 'launcher.exe').write_bytes(b'fixture launcher')
        data_file = self.game / 'launcher_Data' / 'data.unity3d'
        data_file.parent.mkdir(parents=True, exist_ok=True)
        data_file.write_bytes(b'fixture player data')
        self.old = b'ORIGINAL Chinese bundle content'
        self.new = b'PATCHED English bundle content'
        record = {'name': NAME, 'unity_crc': 1, 'hash': hashlib.md5(self.old).hexdigest(),
                  'crc': struct.pack('<I', zlib.crc32(self.old) & 0xffffffff).hex(),
                  'size': len(self.old), 'encrypted': 0, 'tags': [], 'deps': []}
        document = {'version': '2.0.0', 'flags': [1, 0, 1], 'style': 1,
                    'pipeline': 'BuiltinBuildPipeline', 'package': 'DefaultPackage',
                    'revision': REVISION, 'assets': [], 'bundles': [record]}
        raw = manifest.serialize(document)
        (manifest_dir / f'PackageManifest_DefaultPackage_{REVISION}.bytes').write_bytes(raw)
        (manifest_dir / f'PackageManifest_DefaultPackage_{REVISION}.hash').write_text(
            hashlib.md5(raw).hexdigest())
        (manifest_dir / 'PackageManifest_DefaultPackage.version').write_text(REVISION + '\n')
        self.flat = (self.game / 'launcher_Data/StreamingAssets/yoo/DefaultPackage'
                     / (record['hash'] + '.bundle'))
        self.flat.parent.mkdir(parents=True)
        self.flat.write_bytes(self.old)
        bundle_file = self.package / 'bundles' / 'test.bundle'
        bundle_file.parent.mkdir()
        bundle_file.write_bytes(self.new)
        self.payload = {'mode': 'inplace', 'revision': REVISION, 'language': 'en',
                        'patch_version': 'v0.2-test', 'bundles': [{
                            'name': NAME, 'file': 'bundles/test.bundle',
                            'sha256': hashlib.sha256(self.new).hexdigest(),
                            'size': len(self.new)}]}
        self.save_payload()

    def save_payload(self):
        (self.package / 'payload.json').write_text(json.dumps(self.payload), encoding='utf-8')

    def installer(self):
        spec = importlib.util.spec_from_file_location('patch_installer', ROOT / 'install.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(module, 'game_running', return_value=False).start()
        self.module = module
        return module.Installer(self.game, self.package)

    def test_check_is_read_only_and_reports_pending(self):
        installer = self.installer()
        result = installer.check()
        self.assertEqual(result['mode'], 'inplace')
        self.assertEqual(result['pending'], 1)
        self.assertEqual(self.flat.read_bytes(), self.old)
        self.assertFalse((self.game / 'PatchBackups').exists())

    def test_apply_backs_up_then_restore_returns_original(self):
        installer = self.installer()
        result = installer.apply_inplace()
        self.assertEqual(result['status'], 'installed')
        self.assertEqual(result['bundles_written'], 1)
        self.assertEqual(self.flat.read_bytes(), self.new)
        backup = Path(result['backup'])
        state = json.loads((backup / 'state.json').read_text(encoding='utf-8'))
        self.assertEqual(state['mode'], 'inplace')
        saved = [backup / item['file'] for item in state['files'].values()]
        self.assertEqual([p.read_bytes() for p in saved], [self.old])
        self.assertEqual(installer.check()['pending'], 0)
        second = installer.apply_inplace()
        self.assertTrue(second['was_already_installed'])
        self.assertEqual([p.read_bytes() for p in saved], [self.old])
        restored = installer.restore(backup)
        self.assertEqual(restored['bundles_restored'], 1)
        self.assertEqual(self.flat.read_bytes(), self.old)

    def test_restore_accepts_parent_backup_dir(self):
        installer = self.installer()
        result = installer.apply_inplace()
        installer.restore(Path(result['backup']).parent)
        self.assertEqual(self.flat.read_bytes(), self.old)

    def test_restore_rejects_corrupt_backup(self):
        installer = self.installer()
        result = installer.apply_inplace()
        backup = Path(result['backup'])
        state = json.loads((backup / 'state.json').read_text(encoding='utf-8'))
        (backup / next(iter(state['files'].values()))['file']).write_bytes(b'tampered')
        with self.assertRaises(self.module.InstallError):
            installer.restore(backup)
        self.assertEqual(self.flat.read_bytes(), self.new)

    def test_restore_failure_rolls_back_to_installed_state(self):
        installer = self.installer()
        result = installer.apply_inplace()
        installed = self.flat.read_bytes()
        real = installer.atomic_bytes
        calls = {'n': 0}

        def flaky(path, data):
            # gagal sekali saat menulis hasil restore; penulisan rollback sesudahnya normal
            calls['n'] += 1
            if calls['n'] == 1:
                raise OSError('synthetic restore failure')
            return real(path, data)

        with mock.patch.object(installer, 'atomic_bytes', side_effect=flaky):
            with self.assertRaises(OSError):
                installer.restore(result['backup'])
        self.assertEqual(self.flat.read_bytes(), installed)

    def test_apply_blocked_when_running(self):
        installer = self.installer()
        with mock.patch.object(self.module, 'game_running', return_value=True):
            with self.assertRaises(self.module.InstallError):
                installer.apply_inplace()
        self.assertEqual(self.flat.read_bytes(), self.old)
        self.assertFalse((self.game / 'PatchBackups').exists())

    def test_foreign_backup_not_overwritten(self):
        installer = self.installer()
        directory = self.game / 'PatchBackups' / 'unmodified'
        directory.mkdir(parents=True)
        (directory / 'state.json').write_text(json.dumps({'format': 1, 'mode': 'manifest',
                                                          'game': str(self.game)}))
        with self.assertRaises(self.module.InstallError):
            installer.apply_inplace()
        self.assertEqual(self.flat.read_bytes(), self.old)


if __name__ == '__main__':
    unittest.main()
