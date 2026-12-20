# SPDX-License-Identifier: GPL-3.0-or-later
"""Bundle runtime dependencies, retaining the host's glibc and GL drivers."""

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


def bundle(ffmpeg, executable, destination):
    destination = Path(destination)
    library_dir = destination / "lib"
    library_dir.mkdir(parents=True, exist_ok=True)
    copyright_dir = destination / "licenses" / "system-libraries"
    copyright_dir.mkdir(parents=True)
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
            if not (library_dir / library.name).is_file():
                raise RuntimeError(f'Missing bundled Qt dependency: {library.name} (required from {library})')
            continue
        shutil.copy2(library, library_dir / library.name, follow_symlinks=True)
        if library not in private:
            package = package_owner(library)
            copyright_file = Path("/usr/share/doc") / package / "copyright"
            shutil.copy2(copyright_file, copyright_dir / f"{package}.txt")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: bundle_runtime.py FFMPEG_PREFIX DESKTOP_BINARY PACKAGE_DIR")
    bundle(*sys.argv[1:])
