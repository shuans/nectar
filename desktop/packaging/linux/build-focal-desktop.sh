#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# CI-only: build against Ubuntu 20.04, retaining native GL drivers.
set -Eeuo pipefail
trap 'printf "error: Ubuntu 20.04 desktop build failed (exit %s) at line %s: %s\n" "$?" "$LINENO" "$BASH_COMMAND" >&2' ERR
mode="${1:-build}"
if [[ "$mode" != build && "$mode" != prepare ]]; then
    echo "error: usage: build-focal-desktop.sh [prepare|build]" >&2
    exit 1
fi

if [[ "${NECTARLINK_CONTAINER_BUILD:-}" != 1 || "$EUID" != 0 || "$(uname -m)" != x86_64 ]]; then
    echo "error: use a Linux Desktop workflow; this script requires its x86_64 build container." >&2
    exit 1
fi
# shellcheck disable=SC1091
source /etc/os-release
if [[ "$ID" != ubuntu || "$VERSION_ID" != 20.04 ]]; then
    echo "error: the desktop must be built against Ubuntu 20.04 (glibc 2.31)." >&2
    exit 1
fi
linkage="${QT_LINKAGE:?QT_LINKAGE must be static or shared}"
if [[ "$linkage" != static && "$linkage" != shared ]]; then
    echo "error: QT_LINKAGE must be static or shared, got $linkage" >&2
    exit 1
fi

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$root"
prefix="${FOCAL_DESKTOP_DEPS:?FOCAL_DESKTOP_DEPS must name the dependency cache}"
jobs="${BUILD_JOBS:-2}"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
    build-essential gcc-10 g++-10 python3 python3-pip ninja-build bison flex gperf perl \
    pkg-config patchelf git curl ca-certificates xz-utils nasm \
    libgl1-mesa-dev libegl1-mesa-dev libx11-dev libx11-xcb-dev libxcb1-dev \
    libxcb-cursor-dev libxcb-util-dev libxcb-render0-dev libxcb-render-util0-dev \
    libxcb-shape0-dev libxcb-randr0-dev libxcb-xfixes0-dev libxcb-sync-dev \
    libxcb-xinerama0-dev libxcb-xkb-dev libxcb-keysyms1-dev libxcb-image0-dev \
    libxcb-icccm4-dev libxcb-present-dev libxkbcommon-dev libxkbcommon-x11-dev \
    libxi-dev libxrender-dev libxrandr-dev libxcursor-dev libxcomposite-dev \
    libxext-dev libxfixes-dev libxtst-dev libwayland-dev wayland-protocols \
    libdbus-1-dev libfontconfig1-dev libfreetype6-dev libdrm-dev libva-dev \
    libx264-dev libvdpau-dev libssl-dev zlib1g-dev libffi-dev \
    libbz2-dev liblzma-dev libreadline-dev libsqlite3-dev \
    libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev \
    dbus-x11 xvfb xauth mesa-utils shellcheck
export CC=gcc-10 CXX=g++-10
export CARGO_TARGET_X86_64_UNKNOWN_LINUX_GNU_LINKER=gcc-10
export CFLAGS="-march=x86-64 -mtune=generic" CXXFLAGS="-march=x86-64 -mtune=generic"
export CARGO_HOME="$prefix/cargo" RUSTUP_HOME="$prefix/rustup"
export PATH="$CARGO_HOME/bin:$PATH"
export CARGO_BUILD_JOBS="$jobs" CMAKE_BUILD_PARALLEL_LEVEL="$jobs"
export RUSTFLAGS="-C target-cpu=x86-64 -C link-arg=-fuse-ld=bfd"
mkdir -p "$prefix"
stage="$(mktemp -d -t nectarlink-focal-desktop-XXXXXX)"
trap 'rm -rf "$stage"' EXIT

# Qt's SPDX JSON generator needs Python >= 3.9. Build the tools against the
# same glibc baseline as Qt, in an isolated prefix owned by this CI build.
if [[ ! -x "$prefix/python/bin/python3.11" ]]; then
    curl -fL --retry 3 --connect-timeout 30 \
        https://www.python.org/ftp/python/3.11.18/Python-3.11.18.tar.xz -o "$stage/python.tar.xz"
    echo "9120e0a653868f6e3698d36cdd99e5a58903ec9469e448f21d98f7b16d8fa290  $stage/python.tar.xz" | sha256sum -c -
    tar -xf "$stage/python.tar.xz" -C "$stage"
    (
        cd "$stage/Python-3.11.18"
        ./configure --prefix="$prefix/python" --with-ensurepip=install
        make -j"$jobs"
        make altinstall
    )
    rm -rf "$stage/Python-3.11.18" "$stage/python.tar.xz"
fi
"$prefix/python/bin/python3.11" -m venv "$prefix/build-tools"
build_python="$prefix/build-tools/bin/python"
export PATH="$prefix/build-tools/bin:$PATH"
"$build_python" -m pip install cmake==3.30.5 spdx-tools==0.8.3
"$build_python" - <<'PY'
import ctypes
import ssl
import sys
import zlib
import spdx_tools.spdx.clitools.pyspdxtools

if sys.version_info[:3] != (3, 11, 18):
    raise SystemExit(f"error: the build requires Python 3.11.18, got {sys.version}")
print(f"Qt SBOM build interpreter: {sys.executable} (Python {sys.version.split()[0]})")
PY

toolchain=$(awk -F'"' '/^channel = / {print $2; exit}' rust-toolchain.toml)
: "${toolchain:?the pinned Rust toolchain is missing}"
if [[ ! -x "$CARGO_HOME/bin/rustup" ]]; then
    curl -fL --retry 3 --connect-timeout 30 \
        https://static.rust-lang.org/rustup/dist/x86_64-unknown-linux-gnu/rustup-init -o "$stage/rustup-init"
    chmod +x "$stage/rustup-init"
    "$stage/rustup-init" -y --no-modify-path --profile minimal --default-toolchain "$toolchain"
fi
rustup toolchain install "$toolchain" --profile minimal --component rustfmt
cargo fmt --all --check
shellcheck desktop/packaging/linux/build-focal-desktop.sh
cargo test --locked -p xtask

qt="$prefix/qt"
ffmpeg="$prefix/ffmpeg"
if [[ ! -f "$prefix/dependencies-complete" ]]; then
    curl -fL --retry 3 --connect-timeout 30 \
        https://download.qt.io/archive/qt/6.12/6.12.0/single/qt-everywhere-src-6.12.0.tar.xz \
        -o "$stage/qt.tar.xz"
    echo "98ff4f44bac6ec3e1e62ee2a4316ae0e3d15badb015d753cc0268a20db52f165  $stage/qt.tar.xz" | sha256sum -c -
    mkdir "$stage/qt-source" "$stage/qt-build"
    tar -xf "$stage/qt.tar.xz" --strip-components=1 -C "$stage/qt-source" \
        --exclude='*/qtwebengine/*' --exclude='*/qtquick3d/*'
    (
        cd "$stage/qt-build"
        "$stage/qt-source/configure" -prefix "$qt" "-$linkage" -release -opensource -confirm-license \
            -nomake examples -nomake tests \
            -submodules qtbase,qtshadertools,qtdeclarative,qtsvg,qttools \
            -qt-zlib -qt-libpng -qt-libjpeg -qt-freetype -qt-harfbuzz -qt-pcre \
            -no-icu -no-openssl -dbus-linked -xcb -feature-wayland -opengl desktop -- \
            -DQT_GENERATE_SBOM=ON -DQT_SBOM_GENERATE_SPDX_V2_JSON=ON \
            -DQT_SBOM_REQUIRE_GENERATE_SPDX_V2_JSON=ON \
            -DQT_SBOM_PYTHON_INTERP="$build_python" -DPython3_EXECUTABLE="$build_python" \
            '-DCMAKE_C_FLAGS=-march=x86-64 -mtune=generic' \
            '-DCMAKE_CXX_FLAGS=-march=x86-64 -mtune=generic'
        cmake --build .
        cmake --install .
    )
    mkdir -p "$prefix/licenses/qt"
    for module in qtbase qtdeclarative qtshadertools qtsvg qttools; do
        cp -aL "$stage/qt-source/$module/LICENSES" "$prefix/licenses/qt/$module"
    done
    rm -rf "$stage/qt-source" "$stage/qt-build" "$stage/qt.tar.xz"

    curl -fL --retry 3 --connect-timeout 30 https://ffmpeg.org/releases/ffmpeg-7.1.1.tar.xz \
        -o "$stage/ffmpeg.tar.xz"
    echo "733984395e0dbbe5c046abda2dc49a5544e7e0e1e2366bba849222ae9e3a03b1  $stage/ffmpeg.tar.xz" | sha256sum -c -
    tar -xf "$stage/ffmpeg.tar.xz" -C "$stage"
    (
        cd "$stage/ffmpeg-7.1.1"
        ./configure --prefix="$ffmpeg" --cc="$CC" --cxx="$CXX" \
            --enable-shared --disable-static --disable-programs --disable-doc --disable-debug \
            --disable-autodetect --enable-gpl --enable-libx264 \
            --enable-vaapi --enable-libdrm --extra-cflags="$CFLAGS" --extra-cxxflags="$CXXFLAGS"
        make -j"$jobs"
        make install
        mkdir -p "$prefix/licenses/ffmpeg"
        cp COPYING.* LICENSE.md "$prefix/licenses/ffmpeg/"
    )
    touch "$prefix/dependencies-complete"
fi
test "$("$qt/bin/qmake" -query QT_VERSION)" = 6.12.0
if [[ "$linkage" == static ]]; then
    test -f "$qt/lib/libQt6Core.a"
    test ! -e "$qt/lib/libQt6Core.so"
else
    test -f "$qt/lib/libQt6Core.so.6"
    test ! -e "$qt/lib/libQt6Core.a"
fi
test -e "$ffmpeg/lib/libavcodec.so.61"
if [[ "$mode" == prepare ]]; then
    echo "$linkage Qt and FFmpeg dependencies are ready."
    exit 0
fi
export QMAKE="$qt/bin/qmake" QT_ROOT_DIR="$qt" LRELEASE="$qt/bin/lrelease"
export PKG_CONFIG_PATH="$ffmpeg/lib/pkgconfig:$qt/lib/pkgconfig"
export LD_LIBRARY_PATH="$qt/lib:$ffmpeg/lib"

if [[ "$linkage" == static ]]; then
    support="$root/target/static-qt-support"
    mkdir -p "$support"
    bash desktop/packaging/linux/qt-bundle.sh --qml-modules | \
        python3 -c 'import sys; print("\n".join("import " + x.strip().replace("/", ".") for x in sys.stdin) + "\nItem {}")' \
        > "$support/Imports.qml"
    cmake -S desktop/packaging/linux/static-qt -B "$support/build" -G 'Unix Makefiles' \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$qt" -DIMPORTS_QML="$support/Imports.qml"
    cmake --build "$support/build"
    python3 desktop/packaging/linux/static-qt/link_args.py \
        "$support/build/CMakeFiles/nectarlink_static_qt.dir/link.txt" "$support/qt-link-args.rsp"
    export NECTARLINK_STATIC_QT_LINK_ARGS="$support/qt-link-args.rsp"
fi
cargo build --locked --release --target x86_64-unknown-linux-gnu -p nectarlink-desktop -p nectarlink-mcp

version=$(awk -F'"' '/^version = / {print $2; exit}' Cargo.toml)
: "${version:?the workspace version is missing}"
if [[ "$linkage" == static ]]; then
    name="Nectarlink-$version-linux-x86_64-qt-static"
else
    name="Nectarlink-$version-linux-x86_64-ubuntu20.04"
fi
package="$stage/$name"
mkdir -p "$package"
install -m755 target/x86_64-unknown-linux-gnu/release/nectarlink-desktop "$package/nectarlink-desktop"
install -m755 target/x86_64-unknown-linux-gnu/release/nectarlink-agent "$package/nectarlink-agent"
install -m644 LICENSE "$package/LICENSE"
if [[ "$linkage" == shared ]]; then
    bash desktop/packaging/linux/qt-bundle.sh "$QMAKE" "$package/lib" "$package/plugins" "$package/qml"
    cat > "$package/qt.conf" <<'QTCONF'
[Paths]
Prefix = .
Libraries = lib
Plugins = plugins
QmlImports = qml
QTCONF
    shipped="$package"
else
    shipped="$qt"
fi
python3 desktop/packaging/linux/bundle-focal-runtime.py "$ffmpeg" "$package/nectarlink-desktop" "$package" "$qt"
cp -a "$prefix/licenses/qt" "$prefix/licenses/ffmpeg" "$package/licenses/"
cargo xtask notices "$package/THIRD-PARTY-NOTICES.txt" --target x86_64-unknown-linux-gnu \
    --qt "$qt" --shipped "$shipped" --qt-linkage "$linkage"
bash desktop/packaging/linux/build-translations.sh "$package"
bash desktop/packaging/linux/install-icons.sh "$package/share/icons/hicolor"
cat > "$package/run.sh" <<'LAUNCHER'
#!/bin/sh
set -eu
directory=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -f "$directory/qt.conf" ]; then
    export QT_PLUGIN_PATH="$directory/plugins" QML_IMPORT_PATH="$directory/qml" QML2_IMPORT_PATH="$directory/qml"
fi
exec "$directory/nectarlink-desktop" "$@"
LAUNCHER
chmod 755 "$package/run.sh"
cat > "$package/README.txt" <<'README'
NectarLink Desktop for x86_64 Linux (Ubuntu 20.04 / glibc 2.31 or newer)
Open ./nectarlink-desktop or run ./run.sh from your graphical desktop session.
Qt 6.12.0 and its X11, Wayland, input-method and QML plugins are included.
FFmpeg 7.1.1 and its codec libraries are included in lib/.
Phone mirroring does not require system video decoders or GStreamer codecs.
The system's glibc, X11/Wayland, fontconfig, D-Bus, libopengl0 and OpenGL drivers are required.
Sources: https://github.com/shuans/nectar and the URLs in THIRD-PARTY-NOTICES.txt.
README

bash desktop/packaging/linux/check-focal-package.sh "$package" "$linkage"
mkdir -p dist
tar --owner=0 --group=0 --numeric-owner -C "$stage" -czf "dist/$name.tar.gz" "$name"
echo "Built dist/$name.tar.gz"
