#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
trap 'printf "error: Ubuntu 20.04 UI check failed (exit %s) at line %s: %s\n" "$?" "$LINENO" "$BASH_COMMAND" >&2' ERR
package="$(cd "${1:?usage: check-ui.sh PACKAGE_DIR}" && pwd)"
temporary="$(mktemp -d -t nectarlink-focal-ui-XXXXXX)"
trap 'rm -rf "$temporary"' EXIT
mkdir -m700 "$temporary/runtime"
export XDG_RUNTIME_DIR="$temporary/runtime" NECTARLINK_NO_ADB=1
unset LD_LIBRARY_PATH QT_PLUGIN_PATH QML_IMPORT_PATH QML2_IMPORT_PATH
export QT_QPA_PLATFORM=xcb QT_OPENGL=software LIBGL_ALWAYS_SOFTWARE=1
for page in home settings; do
    mkdir "$temporary/$page"
    printf '%s\n' '{"walkthroughCompleted":true}' > "$temporary/$page/desktop-settings.json"
    export NECTARLINK_UI_CHECK_PAGE="$page"
    timeout 120 dbus-run-session -- xvfb-run -a \
        "$package/nectarlink-desktop" --ui-check --data-dir "$temporary/$page"
done
