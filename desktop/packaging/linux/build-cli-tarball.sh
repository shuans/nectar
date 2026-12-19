#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Packs the release CLI for this machine's architecture, with what running it
# as a headless node needs (#731):
#   dist/Nectarlink-<version>-linux-<x86_64|aarch64>-cli.tar.xz
set -euo pipefail

version="${1:?Usage: build-cli-tarball.sh VERSION}"
arch="$(uname -m)"
case "$arch" in
    x86_64|aarch64) ;;
    *) echo "No Linux CLI archive for $arch." >&2; exit 1 ;;
esac
target="$arch-unknown-linux-musl"
binary="target/$target/release/nectarlink"
archive="dist/Nectarlink-${version}-linux-${arch}-cli.tar.xz"
here="desktop/packaging/linux"

if [[ ! -x "$binary" ]]; then
    echo "error: the static CLI binary is missing: $binary; run bash $here/build-cli.sh first." >&2
    exit 1
fi

# Reject a dynamic executable before trying to run it or publishing it.
# A static PIE can have a dynamic section, but no interpreter or NEEDED entries.
program_headers="$(LC_ALL=C readelf -lW "$binary")"
dynamic_section="$(LC_ALL=C readelf -dW "$binary")"
if [[ "$program_headers" == *INTERP* || "$dynamic_section" == *'(NEEDED)'* ]]; then
    echo "error: the CLI must be statically linked: $binary" >&2
    printf '%s\n%s\n' "$program_headers" "$dynamic_section" >&2
    exit 1
fi

"$binary" --version
"$binary" --help >/dev/null

stage=$(mktemp -d)
check=$(mktemp -d)
trap 'rm -rf "$stage" "$check"' EXIT

install -Dm755 "$binary" "$stage/nectarlink"
cargo xtask notices --cli "$stage/THIRD-PARTY-NOTICES.txt" --target "$target"
install -Dm644 LICENSES/GPL-3.0-or-later.txt "$stage/LICENSE-GPL-3.0-or-later.txt"
# The musl runtime is now included in the binary. Upstream's notice:
# https://git.musl-libc.org/cgit/musl/tree/COPYRIGHT?h=v1.2.5
install -Dm644 LICENSES/musl-COPYRIGHT.txt "$stage/LICENSE-musl.txt"
install -Dm644 "$here/nectarlink-node.service" "$stage/systemd/user/nectarlink-node.service"
install -Dm644 "$here/nectarlink-node.system.service" "$stage/systemd/system/nectarlink-node.service"
install -Dm644 "$here/node.toml.example" "$stage/node.toml.example"

mkdir -p dist
tar -C "$stage" -cf - . | xz -9 > "$archive"
tar -xJf "$archive" -C "$check"
test -x "$check/nectarlink"
test -s "$check/LICENSE-musl.txt"
grep -q '^toml ' "$check/THIRD-PARTY-NOTICES.txt"
"$check/nectarlink" --version
# The example config is one the daemon reads.
"$check/nectarlink" --data-dir "$check/data" daemon --config "$check/node.toml.example" --check >/dev/null

echo "Built $archive"
