#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Builds a standalone, static CLI for this Linux machine's architecture.
set -euo pipefail

if [[ "$(uname -s)" != Linux ]]; then
    echo "error: build-cli.sh requires a Linux build host." >&2
    exit 1
fi

arch="$(uname -m)"
case "$arch" in
    x86_64|aarch64) ;;
    *) echo "error: no static Linux CLI build for $arch." >&2; exit 1 ;;
esac

for tool in cargo musl-gcc; do
    if ! command -v "$tool" >/dev/null; then
        echo "error: $tool is required; install the pinned Rust toolchain and musl-tools." >&2
        exit 1
    fi
done

target="$arch-unknown-linux-musl"
cargo build --locked --release -p nectarlink-cli --target "$target"
echo "Built target/$target/release/nectarlink"
