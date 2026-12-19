# SPDX-License-Identifier: GPL-3.0-or-later
"""Export Qt's resolved static plugin objects and libraries for Cargo's linker."""

import json
from pathlib import Path
import shlex
import sys


def link_args(command, directory):
    directory = Path(directory)
    words = shlex.split(command)
    if not words:
        raise ValueError("Qt's linker command is empty")

    def expand(items):
        for item in items:
            if item.startswith("@"):
                response = directory / item[1:]
                yield from expand(shlex.split(response.read_text()))
            else:
                yield item

    args = []
    words = iter(expand(words[1:]))  # The C++ linker driver is supplied by Rust.
    for word in words:
        if word == "-o":
            if next(words, None) is None:
                raise ValueError("Qt's linker command has no output after -o")
            continue
        if word.startswith(("-O", "-D", "-Wl,-rpath,")) or word in ("-rdynamic", "-Wl,-rpath-link"):
            if word == "-Wl,-rpath-link":
                if next(words, None) is None:
                    raise ValueError("Qt's linker command has an empty rpath-link")
            continue
        if word.startswith("-L"):
            path = word[2:] or next(words, None)
            if not path:
                raise ValueError("Qt's linker command has an empty library search path")
            args.append("-L" + str((directory / path).resolve(strict=True)))
        elif word.startswith("-"):
            args.append(word)
        else:
            path = (directory / word).resolve(strict=True)
            if path.name == "main.cpp.o":
                continue
            if "libQt6" in path.name and ".so" in path.name:
                raise ValueError(f"Qt is dynamically linked: {path}")
            if not (path.name.endswith((".o", ".a")) or ".so" in path.name):
                raise ValueError(f"Unexpected Qt link input: {path}")
            args.append(str(path))
    if not any(Path(arg).name == "libQt6Core.a" for arg in args):
        raise ValueError("Qt's linker command does not include static Qt Core")
    if not any(arg.endswith(".o") for arg in args):
        raise ValueError("Qt's linker command does not include plugin initializer objects")
    return ["-Wl,--start-group", *args, "-Wl,--end-group"]


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: link_args.py CMAKE_LINK_TXT OUTPUT_RESPONSE_FILE")
    source, output = map(Path, sys.argv[1:])
    # CMake's Unix Makefiles generator writes link.txt under CMakeFiles/<target>.
    args = link_args(source.read_text(), source.parents[2])
    output.write_text("\n".join(json.dumps(arg, ensure_ascii=False) for arg in args) + "\n")
