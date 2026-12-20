# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[2] / 'desktop/packaging/linux/bundle-focal-runtime.py'
spec = importlib.util.spec_from_file_location('focal_runtime', SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
CHECKER = SOURCE.with_name('check-focal-runtime.py')
checker_spec = importlib.util.spec_from_file_location('focal_runtime_checks', CHECKER)
checker = importlib.util.module_from_spec(checker_spec)
checker_spec.loader.exec_module(checker)


class PackageOwnership(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='nectar-runtime-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'usr/lib').mkdir(parents=True)
        (self.root / 'lib').symlink_to(self.root / 'usr/lib', target_is_directory=True)
        self.library = self.root / 'usr/lib/libtest.so.1'
        self.library.touch()
        self.alias = self.root / 'lib/libtest.so.1'

    def test_accepts_either_installed_path_for_the_same_library(self):
        for loaded, installed in ((self.library, self.alias), (self.alias, self.library)):
            with self.subTest(loaded=loaded), patch.object(
                module.subprocess, 'check_output', return_value=f'libtest1:amd64: {installed}\n'
            ) as query:
                self.assertEqual(module.package_owner(loaded), 'libtest1')
                query.assert_called_once_with(['dpkg-query', '-S', '*/libtest.so.1'], text=True)

    def test_rejects_a_different_library_with_the_same_name(self):
        other = self.root / 'other/libtest.so.1'
        other.parent.mkdir()
        other.touch()
        with patch.object(module.subprocess, 'check_output', return_value=f'other1:amd64: {other}\n'):
            with self.assertRaisesRegex(RuntimeError, 'Cannot identify one package'):
                module.package_owner(self.library)

    def test_rejects_ambiguous_package_ownership(self):
        output = f'first1:amd64: {self.alias}\nsecond1:amd64: {self.library}\n'
        with patch.object(module.subprocess, 'check_output', return_value=output):
            with self.assertRaisesRegex(RuntimeError, 'Cannot identify one package'):
                module.package_owner(self.library)


class LibraryCompatibility(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='nectar-compatibility-test-')
        self.addCleanup(temporary.cleanup)
        self.package = Path(temporary.name)
        self.files = ('nectarlink-desktop', 'nectarlink-agent', 'lib/libQt6Core.so.6',
                      'qml/QtQuick/libqtquick2plugin.so', 'plugins/platforms/libqxcb.so')
        for name in self.files:
            path = self.package / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'\x7fELF')
        self.plugin = self.package / self.files[3]
        self.versions = {}
        self.dependencies = {}
        self.dynamic = {'nectarlink-desktop': '(NEEDED) Shared library: [libQt6Core.so.6]'}

    def output(self, command, **kwargs):
        path = Path(command[-1])
        if command[:2] == ['readelf', '-dW']:
            return self.dynamic.get(path.name, '')
        if command[:2] == ['readelf', '-VW']:
            return self.versions.get(path, 'GLIBC_2.31')
        if command[0] == 'ldd':
            return self.dependencies.get(path, f'libQt6Core.so.6 => {self.package}/lib/libQt6Core.so.6 (0x1234)')
        raise AssertionError(command)

    def check(self):
        with patch.object(checker.subprocess, 'check_output', side_effect=self.output):
            return checker.check_libraries(self.package, 'shared')

    def test_checks_libraries_below_plugin_and_qml_directories(self):
        self.assertEqual(self.check(), len(self.files))
        self.versions[self.plugin] = 'GLIBC_2.34'
        with self.assertRaisesRegex(RuntimeError, 'libqtquick2plugin.so needs glibc 2.34'):
            self.check()

    def test_rejects_missing_plugin_dependencies(self):
        self.dependencies[self.plugin] = 'libmissing.so.1 => not found'
        with self.assertRaisesRegex(RuntimeError, 'Unresolved dependencies'):
            self.check()

    def test_rejects_loading_qt_from_the_build_machine(self):
        self.dependencies[self.plugin] = 'libQt6Core.so.6 => /opt/build/qt/lib/libQt6Core.so.6 (0x1234)'
        with self.assertRaisesRegex(RuntimeError, 'loads Qt outside the package'):
            self.check()

    def test_rejects_wrong_linkage_and_missing_executables(self):
        self.dynamic.clear()
        with self.assertRaisesRegex(RuntimeError, 'expected shared Qt linkage'):
            self.check()
        (self.package / 'nectarlink-agent').unlink()
        with self.assertRaisesRegex(RuntimeError, 'Missing packaged executable'):
            self.check()


class RuntimeBundling(unittest.TestCase):
    def test_bundles_qt_plugin_dependencies_and_retains_host_glibc_and_drivers(self):
        with tempfile.TemporaryDirectory(prefix='nectar-bundle-test-') as temporary:
            root = Path(temporary)
            ffmpeg = root / 'ffmpeg'
            (ffmpeg / 'lib').mkdir(parents=True)
            (ffmpeg / 'lib/libavcodec.so.61').touch()
            package = root / 'package'
            (package / 'lib').mkdir(parents=True)
            (package / 'lib/libQt6Core.so.6').touch()
            plugin = package / 'plugins/libqxcb.so'
            plugin.parent.mkdir()
            plugin.touch()
            libraries = [root / name for name in ('libQt6Core.so.6', 'libxcb-cursor.so.0',
                                                   'libc.so.6', 'libGL.so.1', 'libdrm.so.2')]
            with patch.object(module, 'dependencies', return_value=libraries) as dependencies, \
                    patch.object(module, 'package_owner', return_value='libxcb-cursor0'), \
                    patch.object(module.shutil, 'copy2') as copy:
                module.bundle(ffmpeg, root / 'nectarlink-desktop', package)
            dependencies.assert_any_call(plugin)
            copied = {call.args[1].name for call in copy.call_args_list}
            self.assertIn('libavcodec.so.61', copied)
            self.assertIn('libxcb-cursor.so.0', copied)
            self.assertNotIn('libc.so.6', copied)
            self.assertNotIn('libGL.so.1', copied)
            self.assertNotIn('libdrm.so.2', copied)
            with patch.object(module, 'dependencies', return_value=[libraries[0]]), \
                    self.assertRaisesRegex(RuntimeError, 'Missing bundled Qt dependency'):
                module.bundle(ffmpeg, root / 'nectarlink-desktop', root / 'missing-qt-package')
