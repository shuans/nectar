# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from pathlib import Path
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[2] / 'desktop/packaging/linux/static-qt/link_args.py'
spec = importlib.util.spec_from_file_location('static_qt_link_args', SOURCE)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class StaticQtLinkArgs(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='nectar-qt-link-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ('main.cpp.o', 'plugins.cpp.o', 'libQt6Core.a', 'libQt6Core.so', 'libQt6Quick.a'):
            (self.root / name).touch()

    def test_retains_qt_plugins_and_static_libraries_but_not_the_helper_main(self):
        command = 'c++ -O3 -DNDEBUG main.cpp.o plugins.cpp.o -o helper libQt6Quick.a libQt6Core.a -lpthread'
        args = module.link_args(command, self.root)
        self.assertNotIn(str(self.root / 'main.cpp.o'), args)
        self.assertIn(str(self.root / 'plugins.cpp.o'), args)
        self.assertIn(str(self.root / 'libQt6Core.a'), args)
        self.assertIn('-lpthread', args)
        self.assertEqual(args[0], '-Wl,--start-group')
        self.assertEqual(args[-1], '-Wl,--end-group')

    def test_expands_response_files_and_removes_build_rpaths(self):
        (self.root / 'objects.rsp').write_text('main.cpp.o plugins.cpp.o')
        args = module.link_args('c++ @objects.rsp -Wl,-rpath,/build/qt -L. libQt6Core.a -o helper', self.root)
        self.assertIn('-L' + str(self.root), args)
        self.assertFalse(any('rpath' in arg for arg in args))

    def test_rejects_dynamic_qt_missing_inputs_and_missing_initializers(self):
        for command in (
            'c++ plugins.cpp.o libQt6Core.so -o helper',
            'c++ plugins.cpp.o missing.a libQt6Core.a -o helper',
            'c++ main.cpp.o libQt6Core.a -o helper',
            'c++ plugins.cpp.o -o helper',
        ):
            with self.subTest(command=command), self.assertRaises((ValueError, FileNotFoundError)):
                module.link_args(command, self.root)
