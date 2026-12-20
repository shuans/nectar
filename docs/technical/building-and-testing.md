# Building and Testing

This document covers the pinned toolchain versions, environment variables, build commands, and test suites required to build and verify NectarLink on Windows, Linux and Android.

## Pinned Toolchains

| Component | Required Version | Configuration File / Default Path |
|---|---|---|
| **Rust Toolchain** | `1.100.0` (pinned in [`rust-toolchain.toml`](../../rust-toolchain.toml)) | [`rust-toolchain.toml`](../../rust-toolchain.toml) |
| **Rust Targets** | `x86_64-pc-windows-msvc`, `aarch64-pc-windows-msvc`, `aarch64-unknown-linux-gnu`, `aarch64-linux-android`, `x86_64-linux-android` | Installed via `rustup target add` |
| **MSVC Build Tools** | Visual Studio 2022 Build Tools (C++, `x64` and `ARM64/ARM64EC`) | Windows 11 SDK |
| **Qt 6** | `Qt 6.12` (`msvc2022_64` and `msvc2022_arm64`, QtQuick, QtQuickControls2, QtShaderTools, QtMultimedia) | `C:\Qt\6.12.0\msvc2022_64` / `msvc2022_arm64` |
| **JDK** | JDK `17` or newer (`21` supported) | `JAVA_HOME` |
| **Android SDK** | Platform `37.1` (`compileSdk = 37.1`, `targetSdk = 37`, `minSdk = 26` / Android 8.0) | `%LOCALAPPDATA%\Android\Sdk` |
| **Android NDK** | `30.0.16248370` (or side-by-side NDK configured in `android/app/build.gradle.kts`) | `%LOCALAPPDATA%\Android\Sdk\ndk` |
| **`cargo-ndk`** | `>= 3.5` | Used by Gradle (`buildRustAndroid`) to cross-compile `libnectarlink_ffi.so` |
| **NSIS** | NSIS `3.x` (`makensis.exe`) | Used by `scripts/package.ps1` (`desktop/installer/nectarlink.nsi`) to build the Windows setup installer |

## Environment Variables

When building the Windows desktop client (`nectarlink-desktop`) or running workspace-wide `cargo` commands that compile `desktop/app`, ensure Qt's `bin` folder is on `PATH` or point `QMAKE` to its `qmake.exe`:

```powershell
$env:QMAKE = "C:\Qt\6.12.0\msvc2022_64\bin\qmake.exe"
$env:PATH  = "C:\Qt\6.12.0\msvc2022_64\bin;$env:PATH"
```

When building the Android native library or APK:

```powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"
```

Note: [`scripts/check.ps1`](../../scripts/check.ps1) and [`scripts/package.ps1`](../../scripts/package.ps1) automatically locate the installed Qt and Android SDK paths on Windows if the environment variables are not already set.

## Building Individual Components

### 1. Core Rust Crates and Headless CLI

The core crates (`nectarlink-protocol`, `nectarlink-core`, `nectarlink-ffi`, `nectarlink-cli`) do not depend on Qt and can be built on any machine with the Rust toolchain:

```powershell
cargo build -p nectarlink-protocol -p nectarlink-core -p nectarlink-ffi -p nectarlink-cli
```

To run the headless CLI (`core/nectarlink-cli/`):

```powershell
cargo run -p nectarlink-cli -- --help
```

On x86_64 or ARM64 Linux, build the standalone CLI statically with musl.
Install the pinned Rust toolchain first, then on Debian or Ubuntu:

```sh
sudo apt-get install musl-tools
rustup target add "$(uname -m)-unknown-linux-musl"
bash desktop/packaging/linux/build-cli.sh
```

The binary is `target/<arch>-unknown-linux-musl/release/nectarlink`. It has no
glibc or shared-library dependency, so it can run on older distributions such
as Ubuntu 20.04. The x86_64 build uses the baseline x86-64 instruction set for
both Rust and C dependencies, including older processors without AVX2.
The ARM64 build uses baseline ARMv8-A. Build each architecture on a native
Linux host with its musl compiler; these commands do not cross-compile.

To check and package the binary with its licenses, example config and systemd
units, run `bash desktop/packaging/linux/build-cli-tarball.sh VERSION`.
Packaging rejects binaries with a dynamic loader or shared-library dependencies.
The desktop packages retain their separate glibc requirements.

For a CLI-only build on GitHub, run the **Static CLI** Actions workflow
(`cli.yml`) and choose `x86_64` or `aarch64`. It uploads the checked archive
as an artifact without building the desktop or Android apps.

### 2. Windows Desktop Application (`nectarlink-desktop`)

```powershell
# Debug build
cargo build -p nectarlink-desktop

# Release build (LTO = thin, codegen-units = 1, opt-level = 3)
cargo build --release -p nectarlink-desktop
```

The compiled executable is placed at `target/release/nectarlink-desktop.exe`.

For an older x86_64 Linux desktop, run **Ubuntu 20.04 Linux Desktop**
(`desktop-focal.yml`) in GitHub Actions. It builds both the app and shared Qt
6.12.0 from source inside Ubuntu 20.04, using GCC 10 and baseline x86-64
instructions. The archive includes private Qt, QML, input-method and FFmpeg
libraries. It uses the host's glibc 2.31 or newer, display server and graphics
drivers (including the distribution's `libopengl0` runtime), and does not require
replacing Ubuntu 20.04's system Qt 5. Download
`desktop-linux-x86_64-ubuntu20.04`, extract its `.tar.gz` and open
`nectarlink-desktop` or run `./run.sh`. Each bundled library has a relative
runtime search path, so direct launches also load the private FFmpeg dependencies.
Phone mirroring does not require installing system video decoders or GStreamer
plugins.
CI verifies every bundled ELF library (including QML and platform plugins),
rejects glibc symbols newer than 2.31, decodes an H.264 keyframe, and opens Home
and Settings by launching the executable directly in a fresh Ubuntu 20.04
container without Qt or system video codecs installed. These checks clear
launcher library and Qt paths. Builds run in GitHub, not on the
local machine. The first Qt source build takes longer; dependencies are cached.

For Qt static linking, run the **Static Linux Desktop** Actions
workflow (`desktop-static.yml`). It builds Qt 6.12.0 and its QML, X11, Wayland
and input-method plugins statically inside Ubuntu 20.04 with GCC 10 and the
baseline x86-64 instruction set. The desktop still uses the system's glibc
(2.31 or newer), display server and OpenGL drivers. Matching FFmpeg libraries
are included for phone mirroring and audio; this is a Qt-static build, not a
fully static musl executable.

Download `desktop-linux-x86_64-qt-static`, extract its `.tar.gz`, then run
`./run.sh` from the extracted directory in your graphical session. No Qt
installation is needed. The workflow rejects dynamically linked Qt and newer
glibc symbols, checks the media codecs, then opens Home and Settings in a
fresh Ubuntu 20.04 container without Qt installed. Qt's first source build
takes longer; the installed dependencies are cached for subsequent builds.

### 3. Windows Virtual Camera DLL (`nectarlink-vcam`)

```powershell
cargo build --release -p nectarlink-vcam
```

Produces `target/release/nectarlink_vcam.dll`. The desktop app registers its COM classes and the Frame Server source on Windows 11 or the DirectShow capture filter on Windows 10. Build the desktop app (section 2), then run in an elevated PowerShell prompt:

```powershell
target\release\nectarlink-desktop.exe --register-vcam
```

`--unregister-vcam` removes the registration again.

> **Debug builds and Frame Server.** The virtual camera is loaded by the Windows
> Frame Server service, which runs as `NT AUTHORITY\LocalService` and cannot
> read files under your user profile. Registering
> `target\debug\nectarlink_vcam.dll` therefore succeeds, but starting the camera
> fails with `0x80070005` (access denied). Test with the installed build, which
> keeps the DLL in its install folder (under `C:\Program Files\Nectarlink` by
> default); to test a local DLL, stop the `FrameServer` service
> (`Stop-Service FrameServer`), copy it over the installed DLL, and run the
> installed `nectarlink-desktop.exe --register-vcam` elevated.

### 4. Design Tokens and Third-Party Notices (`cargo xtask`)

[`tools/xtask`](../../tools/xtask/src/main.rs) generates platform design-system files from [`docs/design/tokens.json`](../../docs/design/tokens.json) and compiles the third-party license attribution bundle:

```powershell
# Regenerate desktop/app/qml/Tokens.qml and android/.../ui/theme/Tokens.kt
cargo xtask tokens

# Verify generated token files are up to date without modifying disk
cargo xtask tokens --check

# Write the third-party notices a desktop package ships (Windows by default;
# the packaging scripts pass --target for Linux and macOS). A package that
# bundles Qt also passes the Qt install and the folder it ships, so the notices
# list the third-party code inside Qt's libraries, from Qt's own bill of
# materials (<Qt>/sbom, Qt 6.8 and later)
cargo xtask notices THIRD-PARTY-NOTICES.txt --target x86_64-unknown-linux-gnu \
  --qt ~/Qt/6.12.0/gcc_64 --shipped path/to/package/usr/lib/nectarlink
```

### 5. Android Native Library, Kotlin Bindings, and APK

[`android/app/build.gradle.kts`](../../android/app/build.gradle.kts) registers `buildRustAndroid` and `generateUniffiBindings` tasks that automatically invoke `cargo ndk` (`arm64-v8a` and `x86_64`) and `uniffi-bindgen` before compiling Kotlin sources:

```powershell
Push-Location android
# Debug APK (builds arm64-v8a + x86_64 JNI libs and regenerates UniFFI Kotlin bindings):
.\gradlew.bat assembleGithubDebug

# Fast single-ABI build for an attached arm64 phone:
.\gradlew.bat assembleGithubDebug -Pnectarlink.abis=arm64-v8a

# Release APK (the GitHub build):
.\gradlew.bat assembleGithubRelease

# The Google Play bundle and the F-Droid APK, unsigned (see app-stores.md):
.\gradlew.bat bundlePlayRelease assembleFdroidRelease -Pnectarlink.abis=arm64-v8a,armeabi-v7a,x86_64
Pop-Location
```

The app comes in three builds (`github`, `play`, `fdroid`); [app-stores.md](app-stores.md)
says what each leaves out and how CI checks them.

### 6. Full Release Packaging (`scripts/package.ps1`)

To stage the release desktop binary, `nectarlink_vcam.dll`, `windeployqt` Qt runtime DLLs and QML modules, `THIRD-PARTY-NOTICES.txt`, and Sparse Package manifest (`AppxManifest.xml`), and build the NSIS setup installer (`desktop/installer/nectarlink.nsi`):

```powershell
# Full release build + staging + NSIS installer (default x64):
powershell -ExecutionPolicy Bypass -File scripts\package.ps1

# Full release build + staging + NSIS installer for Windows 11 ARM64:
powershell -ExecutionPolicy Bypass -File scripts\package.ps1 -Arch arm64

# Stage files into target\package\Nectarlink\ without running makensis:
powershell -ExecutionPolicy Bypass -File scripts\package.ps1 -StageOnly
```

Artifacts are written to `target/package/`:
- `target/package/Nectarlink/` (staged portable directory)
- `target/package/Nectarlink-<version>-x64-setup.exe` or `Nectarlink-<version>-arm64-setup.exe` (NSIS installer when `makensis.exe` is installed)

## Running the Test Suites

### Full Pre-Commit Verification (`scripts/check.ps1`)

The canonical one-command verification script runs `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, `cargo test --workspace`, `scripts/check-headers.ps1`, `cargo xtask tokens --check`, and `cargo deny`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1

# Also verify Android NDK cross-compilation and Gradle assembleGithubDebug:
powershell -ExecutionPolicy Bypass -File scripts\check.ps1 -Android -Arm64
```

### Targeted Rust Test Suites

```powershell
# Protocol framing, pairing SAS/QR proofs, and video packetization tests
cargo test -p nectarlink-protocol

# Core unit tests (SQLite store v12, send_queue FIFO/TTL/replacement, ADB/USB tunnel, OKLab palette, clipboard vault)
cargo test -p nectarlink-core --lib

# End-to-end two-device QUIC integration tests (pairing, capabilities, transfers, pause/resume)
cargo test -p nectarlink-core --test two_devices

# Scale benchmarks, opt-in (4 GiB transfer, 10,000 notifications, 5,000 timeline entries, encrypted clipboard history)
cargo test -p nectarlink-core --release --features perf-tests --test scale_tests -- --ignored

# The weekly workflow (.github/workflows/weekly.yml) runs these, the transfer
# benchmarks and the real relay tests on GitHub every Monday, or by hand

# UniFFI binding round-trip tests
cargo test -p nectarlink-ffi

# Desktop notification store, localhost HTTP API auth/CORS guards, and vcam shared memory tests
cargo test -p nectarlink-desktop -p nectarlink-vcam
```

### Frame Times

To measure how smoothly the desktop app draws before and after a change, see
[Measuring Smoothness](measuring-smoothness.md).

### Android Lint and Unit Tests

```powershell
Push-Location android
.\gradlew.bat compileGithubDebugKotlin testGithubDebugUnitTest
Pop-Location
```
