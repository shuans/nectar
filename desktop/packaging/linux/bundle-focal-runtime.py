# SPDX-License-Identifier: GPL-3.0-or-later
"""Bundle runtime dependencies, retaining the host's glibc and GL drivers."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

GLIBC = re.compile(r"lib(c|m|mvec|pthread|dl|rt|resolv|util|anl)\.so\.")
GRAPHICS = re.compile(r"lib(GL|EGL|GLES|OpenGL|glapi|drm|gbm|vulkan|nvidia|cuda|xatracker)")


def dependencies(path):
    output = subprocess.check_output(["ldd", str(path)], text=True, stderr=subprocess.STDOUT)
    if "not found" in output:
        raise RuntimeError(f"Unresolved libraries for {path}:\n{output}")
    for line in output.splitlines():
        match = re.match(r"\s*\S+ => (/.*?) \(0x", line)
        if match:
            yield Path(match[1])


def package_owner(library):
    library = Path(library)
    resolved = library.resolve(strict=True)
    output = subprocess.check_output(['dpkg-query', '-S', '*/' + library.name], text=True)
    owners = set()
    for line in output.splitlines():
        owner, installed_path = line.rsplit(': ', 1)
        if Path(installed_path).resolve(strict=True) == resolved:
            owners.add(owner.split(':', 1)[0])
    if len(owners) != 1:
        raise RuntimeError(f'Cannot identify one package owning {library}:\n{output}')
    return owners.pop()


def copy_qt_library(library, qt_library_dir, library_dir):
    source = library.resolve(strict=True)
    if source.parent != qt_library_dir:
        raise RuntimeError(f'Qt dependency is outside the selected Qt install: {library} -> {source}')
    target = library_dir / source.name
    if not target.is_file():
        shutil.copy2(source, target)
        print(f'Bundled Qt dependency: {source.name}')
    alias = library_dir / library.name
    if alias.name != target.name:
        if not alias.exists() and not alias.is_symlink():
            alias.symlink_to(target.name)
        if alias.resolve(strict=True) != target.resolve(strict=True):
            raise RuntimeError(f'Bundled Qt dependency has a conflicting SONAME: {alias}')


def relocate_runtime(destination):
    destination = Path(destination).resolve(strict=True)
    library_dir = destination / 'lib'
    patched = 0
    for library in sorted(destination.rglob('*')):
        if library.is_symlink() or not library.is_file():
            continue
        with library.open('rb') as binary:
            if binary.read(4) != b'\x7fELF':
                continue
        relative = os.path.relpath(library_dir, library.parent)
        runpath = '$ORIGIN' if relative == '.' else '$ORIGIN/' + relative
        # RUNPATH applies only to direct dependencies. Each library, including
        # dlopened codecs and Qt plugins, must locate its own bundled children.
        subprocess.run(['patchelf', '--set-rpath', runpath, str(library)], check=True)
        patched += 1
    print(f'Set relocatable library paths on {patched} bundled ELF files.')


def bundle(ffmpeg, executable, destination, qt):
    destination = Path(destination)
    library_dir = destination / "lib"
    library_dir.mkdir(parents=True, exist_ok=True)
    copyright_dir = destination / "licenses" / "system-libraries"
    copyright_dir.mkdir(parents=True)
    qt_library_dir = (Path(qt) / 'lib').resolve(strict=True)
    private = list((Path(ffmpeg) / "lib").glob("*.so.*"))
    if not any(path.name.startswith("libavcodec.so.") for path in private):
        raise RuntimeError(f"No FFmpeg shared libraries in {ffmpeg}")
    libraries = set(private)
    for path in [*private, Path(executable), *sorted(destination.rglob('*.so*'))]:
        libraries.update(dependencies(path))
    for library in sorted(libraries):
        if GLIBC.match(library.name) or GRAPHICS.match(library.name) or library.name.startswith("ld-linux"):
            continue
        if library.name.startswith('libQt6'):
            # ldd includes the complete dependency tree for each shipped plugin.
            # Keep the real filename for Qt's SBOM as well as its runtime SONAME.
            copy_qt_library(library, qt_library_dir, library_dir)
            continue
        shutil.copy2(library, library_dir / library.name, follow_symlinks=True)
        if library not in private:
            package = package_owner(library)
            copyright_file = Path("/usr/share/doc") / package / "copyright"
            shutil.copy2(copyright_file, copyright_dir / f"{package}.txt")
    relocate_runtime(destination)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit("usage: bundle-focal-runtime.py FFMPEG_PREFIX DESKTOP_BINARY PACKAGE_DIR QT_PREFIX")
    bundle(*sys.argv[1:])
