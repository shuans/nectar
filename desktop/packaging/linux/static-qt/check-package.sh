#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
trap 'printf "error: static Qt package check failed (exit %s) at line %s: %s\n" "$?" "$LINENO" "$BASH_COMMAND" >&2' ERR
package="$(cd "${1:?usage: check-package.sh PACKAGE_DIR}" && pwd)"
export LD_LIBRARY_PATH="$package/lib"
python3 - "$package" <<'PY'
import ctypes
from pathlib import Path
import re
import subprocess
import sys

package = Path(sys.argv[1])
for path in [package / 'nectarlink-desktop', package / 'nectarlink-agent', *sorted((package / 'lib').iterdir())]:
    dynamic = subprocess.check_output(['readelf', '-dW', str(path)], text=True)
    if re.search(r'\(NEEDED\).*libQt6', dynamic) or path.name.startswith('libQt6'):
        raise SystemExit(f'Qt must be statically linked: {path}')
    versions = subprocess.check_output(['readelf', '-VW', str(path)], text=True)
    for version in re.findall(r'\bGLIBC_(\d+(?:\.\d+)+)', versions):
        if tuple(map(int, version.split('.'))) > (2, 31):
            raise SystemExit(f'{path} needs glibc {version}, newer than Ubuntu 20.04')
    dependencies = subprocess.check_output(['ldd', str(path)], text=True, stderr=subprocess.STDOUT)
    if 'not found' in dependencies:
        raise SystemExit(f'Unresolved dependencies for {path}:\n{dependencies}')

codec = ctypes.CDLL(str(package / 'lib/libavcodec.so.61'))
codec.avcodec_find_decoder_by_name.argtypes = [ctypes.c_char_p]
codec.avcodec_find_decoder_by_name.restype = ctypes.c_void_p
for name in (b'h264', b'hevc', b'aac'):
    if not codec.avcodec_find_decoder_by_name(name):
        raise SystemExit(f'Missing phone media decoder: {name.decode()}')
codec.avcodec_find_encoder_by_name.argtypes = [ctypes.c_char_p]
codec.avcodec_find_encoder_by_name.restype = ctypes.c_void_p
for name in (b'libx264', b'h264_vaapi', b'aac'):
    if not codec.avcodec_find_encoder_by_name(name):
        raise SystemExit(f'Missing media encoder: {name.decode()}')
print('Qt is static; glibc <= 2.31, runtime dependencies and media codecs passed.')
PY
"$package/run.sh" --version
