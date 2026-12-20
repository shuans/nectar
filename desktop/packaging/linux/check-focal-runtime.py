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
        for name, loaded in re.findall(r'(\S+) => (/\S+)', dependencies):
            if (package / 'lib' / name).is_file() and package not in Path(loaded).resolve().parents:
                raise RuntimeError(f'{path} loads a bundled dependency outside the package: {loaded}')
    return checked


def check_h264_frame(codec):
    # The same 64x64 Annex B keyframe used by linux_video_software_test.cpp.
    keyframe = bytes.fromhex(
        '000000016742c00ad90426c044000003000400000300c83c489920'
        '0000000168cb83cb200000016588840af118a00027a71c0004be23800082ec'
        '9c9c9d75d75d75d75d75d75e'
    )
    pointer = ctypes.c_void_p
    signatures = {
        'avcodec_alloc_context3': ([pointer], pointer),
        'avcodec_open2': ([pointer, pointer, pointer], ctypes.c_int),
        'avcodec_send_packet': ([pointer, pointer], ctypes.c_int),
        'avcodec_receive_frame': ([pointer, pointer], ctypes.c_int),
        'avcodec_free_context': ([ctypes.POINTER(pointer)], None),
        'av_packet_alloc': ([], pointer),
        'av_packet_from_data': ([pointer, pointer, ctypes.c_int], ctypes.c_int),
        'av_packet_free': ([ctypes.POINTER(pointer)], None),
        'av_frame_alloc': ([], pointer),
        'av_frame_free': ([ctypes.POINTER(pointer)], None),
        'av_mallocz': ([ctypes.c_size_t], pointer),
        'av_free': ([pointer], None),
        'av_strerror': ([ctypes.c_int, pointer, ctypes.c_size_t], ctypes.c_int),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(codec, name)
        function.argtypes, function.restype = arguments, result

    def check(result, operation):
        if result < 0:
            error = ctypes.create_string_buffer(256)
            codec.av_strerror(result, error, len(error))
            raise RuntimeError(f'Bundled H.264 decoder: {operation}: {error.value.decode()} ({result})')

    decoder = codec.avcodec_find_decoder_by_name(b'h264')
    context = pointer(codec.avcodec_alloc_context3(decoder))
    packet = pointer(codec.av_packet_alloc())
    frame = pointer(codec.av_frame_alloc())
    data = pointer()
    try:
        if not context or not packet or not frame:
            raise RuntimeError('Bundled H.264 decoder: cannot allocate decoder, packet or frame')
        check(codec.avcodec_open2(context, decoder, None), 'open decoder')
        # FFmpeg 7.1 requires AV_INPUT_BUFFER_PADDING_SIZE (64) zero bytes.
        data = pointer(codec.av_mallocz(len(keyframe) + 64))
        if not data:
            raise RuntimeError('Bundled H.264 decoder: cannot allocate padded video data')
        ctypes.memmove(data, keyframe, len(keyframe))
        check(codec.av_packet_from_data(packet, data, len(keyframe)), 'create packet')
        data = pointer()  # The packet now owns the allocated buffer.
        check(codec.avcodec_send_packet(context, packet), 'send keyframe')
        check(codec.avcodec_send_packet(context, None), 'drain decoder')
        check(codec.avcodec_receive_frame(context, frame), 'decode keyframe')
    finally:
        codec.av_free(data)
        codec.av_frame_free(ctypes.byref(frame))
        codec.av_packet_free(ctypes.byref(packet))
        codec.avcodec_free_context(ctypes.byref(context))
    print('Bundled H.264 keyframe decoded.')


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
    check_h264_frame(codec)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit('usage: check-focal-runtime.py PACKAGE_DIR static|shared')
    checked = check_libraries(sys.argv[1], sys.argv[2])
    check_codecs(sys.argv[1])
    print(f'{checked} ELF files checked: Qt {sys.argv[2]}, glibc <= 2.31, runtime dependencies and media codecs passed.')
