# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[2] / 'desktop/packaging/linux/static-qt/bundle_runtime.py'
spec = importlib.util.spec_from_file_location('static_qt_runtime', SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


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
