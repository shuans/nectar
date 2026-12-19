# SPDX-License-Identifier: GPL-3.0-or-later
"""Bundle FFmpeg and its dependencies, retaining the host's glibc and GL drivers."""

from pathlib import Path
import re
import shutil
import subprocess
import sys

GLIBC = re.compile(r"lib(c|m|mvec|pthread|dl|rt|resolv|util|anl)\.so\.")


def dependencies(path):
    output = subprocess.check_output(["ldd", str(path)], text=True, stderr=subprocess.STDOUT)
    if "not found" in output:
        raise RuntimeError(f"Unresolved libraries for {path}:\n{output}")
    for line in output.splitlines():
        match = re.match(r"\s*\S+ => (/.*?) \(0x", line)
        if match:
            yield Path(match[1])


def bundle(ffmpeg, executable, destination):
    destination = Path(destination)
    library_dir = destination / "lib"
    library_dir.mkdir(parents=True)
    copyright_dir = destination / "licenses" / "system-libraries"
    copyright_dir.mkdir(parents=True)
    private = list((Path(ffmpeg) / "lib").glob("*.so.*"))
    if not any(path.name.startswith("libavcodec.so.") for path in private):
        raise RuntimeError(f"No FFmpeg shared libraries in {ffmpeg}")
    libraries = set(private)
    for path in private:
        libraries.update(dependencies(path))
    libraries.update(
        path for path in dependencies(executable)
        if path.name.startswith(("libstdc++.", "libgcc_s."))
    )
    for library in sorted(libraries):
        if GLIBC.match(library.name) or library.name.startswith("ld-linux"):
            continue
        shutil.copy2(library, library_dir / library.name, follow_symlinks=True)
        if library not in private:
            owner = subprocess.check_output(["dpkg-query", "-S", str(library.resolve())], text=True)
            package = owner.split(": ", 1)[0].split(":", 1)[0]
            copyright_file = Path("/usr/share/doc") / package / "copyright"
            shutil.copy2(copyright_file, copyright_dir / f"{package}.txt")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: bundle_runtime.py FFMPEG_PREFIX DESKTOP_BINARY PACKAGE_DIR")
    bundle(*sys.argv[1:])
