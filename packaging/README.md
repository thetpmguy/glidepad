# Desktop installers

Glidepad includes its own Python runtime, Tk, voice libraries and desktop input
libraries. The first transcription downloads Whisper model weights. Tesseract is
an optional separate install for text-only models. Install the MCP server from
the Python package if a harness needs stdio integration.

## Install

Choose the artifact matching your computer. Unzip the downloaded Actions artifact
once to find the installer and its SHA-256 checksum.

| Computer | Installer | How to open Glidepad |
| --- | --- | --- |
| Windows x64 | `Glidepad-<version>-windows-x64.exe` | Run the installer, then select Glidepad in Start. It installs for your user. |
| macOS | `Glidepad-<version>-macos-<architecture>.dmg` | Open the disk image and drag Glidepad into Applications. Launch it from there. |
| Debian or Ubuntu on X11 | `Glidepad-<version>-<architecture>.deb` | Open the package in the software installer or run `sudo apt install ./Glidepad-*.deb`. Launch Glidepad from Applications. |

Use the matching CPU architecture. Apple silicon is arm64. Linux x86-64 is
amd64. The Debian package sets its minimum glibc version from the symbols
used by the included binaries. A local build on a newer Linux distribution may need newer system
libraries than the Ubuntu CI artifact.

These are development builds. The macOS bundle has an ad hoc signature and
is not notarized. Windows installers are unsigned. Your operating system may
block them. Use the source launcher if you cannot use these installers. Desktop
control needs Accessibility and Screen Recording permission on macOS. Only
grant microphone access if you want dictation or voice interruption. For the
optional global shortcut, macOS may also ask for **System Settings → Privacy
& Security → Input Monitoring**. Enable it for the copy of Glidepad in
Applications, then quit and reopen Glidepad.

## Build in GitHub Actions

Open **Actions → Build desktop installers → Run workflow** or push a version
tag matching `pyproject.toml`, such as `v0.5.0`. Each OS builds on a matching
runner. The workflow extracts, mounts or installs the artifact and runs
`--self-test` and the graphical `--test-bar` and `--test-practice` against that copy before uploading. The GUI check includes a simulated voice command and a correction with the microphone, provider and desktop replaced by test doubles. Download the platform archive
from the completed run's **Artifacts** section. By default it does not create
a public release. Maintainers can select the prerelease option on main to publish after every platform passes.
Choose a new version in `pyproject.toml` before publishing an update to an
existing release. The Mac self-test imports the shortcut backend without
listening for keystrokes. Test the shortcut from another app on a Mac with
permission granted before relying on it.

On Linux run `sha256sum -c Glidepad-*.sha256` in the extracted directory.
On macOS use `shasum -a 256 -c Glidepad-*.sha256`. On Windows compare
`(Get-FileHash .\Glidepad-*.exe).Hash` with the hash in the adjacent file.
These checks detect file damage. Check the origin of the download separately.

## Build locally

Build on the target operating system using Python 3.12 with Tk, a clean virtual
environment and a checkout of this project. On Windows install Inno Setup 6
and use 64-bit Python. On macOS use the Python.org distribution and Apple's
Command Line Tools. On Debian or Ubuntu install `python3-venv python3-tk
libportaudio2 libxtst6 dpkg binutils build-essential python3-dev`. Building Linux input
drivers from source can require the kernel headers in `linux-libc-dev`.

From the repository root on Linux or macOS run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install ".[voice]" "pyinstaller>=6.14,<7"
.venv/bin/python packaging/build.py
```

On Windows run

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install ".[voice]" "pyinstaller>=6.14,<7"
.venv\Scripts\python.exe packaging\build.py
```

The installer and checksum are in `dist/`. Build outputs for the same version
are replaced. Run the matching command below to check the frozen app.

| Platform | Command |
| --- | --- |
| Linux | `dist/Glidepad/Glidepad --self-test` |
| macOS | `dist/Glidepad.app/Contents/MacOS/Glidepad --self-test` |
| Windows PowerShell | `(Start-Process dist\Glidepad\Glidepad.exe -ArgumentList '--self-test' -PassThru -Wait).ExitCode` |

A zero exit status verifies the bundled self-test. Before distributing builds,
also try the practice task, dictation, interruption, permissions, action review
and cancellation on the target OS. Review third-party notices and applicable
redistribution terms for the libraries included in the build.
