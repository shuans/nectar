#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
trap 'printf "error: Ubuntu 20.04 package check failed (exit %s) at line %s: %s\n" "$?" "$LINENO" "$BASH_COMMAND" >&2' ERR
package="$(cd "${1:?usage: check-focal-package.sh PACKAGE_DIR static|shared}" && pwd)"
linkage="${2:?specify static or shared Qt linkage}"
if [[ "$linkage" != static && "$linkage" != shared ]]; then
    echo "error: Qt linkage must be static or shared, got $linkage" >&2
    exit 1
fi
export LD_LIBRARY_PATH="$package/lib"
directory="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "$directory/check-focal-runtime.py" "$package" "$linkage"
"$package/run.sh" --version
