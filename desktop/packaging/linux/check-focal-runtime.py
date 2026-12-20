# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate every ELF in a package against the Ubuntu 20.04 runtime baseline."""

import ctypes
from pathlib import Path
import re
import subprocess
import sys


def check_libraries(package, linkage):
    package = Path(package).resolve()
    if linkage not in ('static', 'shared'):
        raise ValueError(f'Qt linkage must be static or shared, got {linkage}')
    for name in ('nectarlink-desktop', 'nectarlink-agent'):
        if not (package / name).is_file():
            raise RuntimeError(f'Missing packaged executable: {package / name}')
    desktop = package / 'nectarlink-desktop'
    dynamic = subprocess.check_output(['readelf', '-dW', str(desktop)], text=True)
    links_qt = bool(re.search(r'\(NEEDED\).*libQt6', dynamic))
    if links_qt != (linkage == 'shared'):
        raise RuntimeError(f'{desktop}: expected {linkage} Qt linkage, got:\n{dynamic}')
    checked = 0
    for path in sorted(package.rglob('*')):
        if not path.is_file():
            continue
        with path.open('rb') as binary:
            if binary.read(4) != b'\x7fELF':
                continue
        checked += 1
        dynamic = subprocess.check_output(['readelf', '-dW', str(path)], text=True)
        if linkage == 'static' and (re.search(r'\(NEEDED\).*libQt6', dynamic) or path.name.startswith('libQt6')):
            raise RuntimeError(f'Qt must be statically linked: {path}')
        versions = subprocess.check_output(['readelf', '-VW', str(path)], text=True)
        for version in re.findall(r'\bGLIBC_(\d+(?:\.\d+)+)', versions):
            if tuple(map(int, version.split('.'))) > (2, 31):
                raise RuntimeError(f'{path} needs glibc {version}, newer than Ubuntu 20.04')
        dependencies = subprocess.check_output(['ldd', str(path)], text=True, stderr=subprocess.STDOUT)
        if 'not found' in dependencies:
            raise RuntimeError(f'Unresolved dependencies for {path}:\n{dependencies}')
        for loaded in re.findall(r'libQt6\S+ => (\S+)', dependencies):
            if package not in Path(loaded).resolve().parents:
                raise RuntimeError(f'{path} loads Qt outside the package: {loaded}')
    return checked


def check_codecs(package):
    codec = ctypes.CDLL(str(Path(package) / 'lib/libavcodec.so.61'))
    codec.avcodec_find_decoder_by_name.argtypes = [ctypes.c_char_p]
    codec.avcodec_find_decoder_by_name.restype = ctypes.c_void_p
    for name in (b'h264', b'hevc', b'aac'):
        if not codec.avcodec_find_decoder_by_name(name):
            raise RuntimeError(f'Missing phone media decoder: {name.decode()}')
    codec.avcodec_find_encoder_by_name.argtypes = [ctypes.c_char_p]
    codec.avcodec_find_encoder_by_name.restype = ctypes.c_void_p
    for name in (b'libx264', b'h264_vaapi', b'aac'):
        if not codec.avcodec_find_encoder_by_name(name):
            raise RuntimeError(f'Missing media encoder: {name.decode()}')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: check-focal-runtime.py PACKAGE_DIR static|shared')
    checked = check_libraries(sys.argv[1], sys.argv[2])
    check_codecs(sys.argv[1])
    print(f'{checked} ELF files checked: Qt {sys.argv[2]}, glibc <= 2.31, runtime dependencies and media codecs passed.')
