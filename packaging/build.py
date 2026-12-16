"""Build an installer for the current operating system in a dedicated venv."""

import hashlib
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
WORK = ROOT / "build" / "native"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))[
    "project"
]["version"]


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def app_icon():
    icon = Image.new("RGBA", (1024, 1024))
    pen = ImageDraw.Draw(icon)
    pen.rounded_rectangle((16, 16, 1008, 1008), 232, "#087765")
    pen.polygon([(146, 464), (855, 208), (407, 568)], "#ffffff")
    pen.polygon([(477, 637), (855, 208), (646, 839)], "#b5fae5")
    pen.polygon([(405, 567), (855, 208), (477, 637), (406, 760)], "#12293a")
    suffix = {"darwin": ".icns", "win32": ".ico", "linux": ".png"}[sys.platform]
    path = WORK / ("glidepad" + suffix)
    if suffix == ".png":
        icon = icon.resize((256, 256), Image.Resampling.LANCZOS)
    icon.save(path)
    return path


def freeze(icon):
    backend = {"darwin": "darwin", "win32": "win32", "linux": "xorg"}[sys.platform]
    options = [
        "--name=Glidepad",
        "--noconfirm",
        "--onedir",
        "--windowed",
        "--noupx",
        f"--specpath={WORK}",
        f"--workpath={WORK}",
        f"--distpath={DIST}",
        f"--paths={ROOT}",
        f"--add-data={ROOT / 'LICENSE'}{os.pathsep}.",
        f"--hidden-import=pynput.mouse._{backend}",
        f"--hidden-import=pynput.keyboard._{backend}",
        "--hidden-import=webrtcvad",
        "--collect-data=faster_whisper",
        "--collect-binaries=ctranslate2",
        "--collect-binaries=onnxruntime",
        "--collect-submodules=huggingface_hub",
        "--recursive-copy-metadata=glidepad",
        "--recursive-copy-metadata=faster-whisper",
        "--recursive-copy-metadata=sounddevice",
        "--copy-metadata=webrtcvad-wheels",
    ]
    if sys.platform == "linux":
        options.append("--collect-submodules=Xlib")
        # Standalone Python builds can put Tcl/Tk outside the loader's search
        # path, so PyInstaller's ldd pass on _tkinter misses these libraries.
        libdir = Path(sys.base_prefix) / "lib"
        for pattern in ("libtcl*.so", "libtk*.so"):
            options.extend(f"--add-binary={lib}:." for lib in libdir.glob(pattern))
    else:
        options.extend([f"--icon={icon}", "--collect-binaries=_sounddevice_data"])
    if sys.platform == "darwin":
        options.append("--osx-bundle-identifier=org.glidepad.desktop")
    run(
        sys.executable,
        "-m",
        "PyInstaller",
        *options,
        ROOT / "packaging" / "launcher.py",
    )


def required_glibc(payload):
    """Use the highest imported glibc symbol, not the builder's release number."""
    versions = []
    for binary in payload.rglob("*"):
        if binary.is_symlink() or not binary.is_file():
            continue
        with binary.open("rb") as fp:
            if fp.read(4) != b"\x7fELF":
                continue
        info = subprocess.check_output(
            ["readelf", "--version-info", "--wide", binary],
            env={**os.environ, "LC_ALL": "C"},
        )
        for version in re.findall(rb"Name: GLIBC_([0-9.]+)", info):
            versions.append(tuple(map(int, version.split(b"."))))
    if not versions:
        raise RuntimeError("Could not find required glibc symbols in desktop app")
    return ".".join(map(str, max(versions)))


def linux(icon):
    arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    glibc = required_glibc(DIST / "Glidepad")
    output = DIST / f"Glidepad-{VERSION}-{arch}.deb"
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        stage = Path(tmp)
        shutil.copytree(DIST / "Glidepad", stage / "opt/glidepad", symlinks=True)
        for folder in [
            "DEBIAN",
            "usr/bin",
            "usr/share/applications",
            "usr/share/icons/hicolor/256x256/apps",
            "usr/share/doc/glidepad",
        ]:
            (stage / folder).mkdir(parents=True)
        shutil.copyfile(
            icon, stage / "usr/share/icons/hicolor/256x256/apps/glidepad.png"
        )
        shutil.copyfile(ROOT / "LICENSE", stage / "usr/share/doc/glidepad/copyright")
        (stage / "usr/bin/glidepad").symlink_to("/opt/glidepad/Glidepad")
        (stage / "usr/share/applications/glidepad.desktop").write_text(
            """[Desktop Entry]
Type=Application
Name=Glidepad
Comment=Review desktop actions suggested by your model
Exec=/opt/glidepad/Glidepad
Icon=glidepad
Terminal=false
Categories=Utility;Accessibility;
""",
            encoding="utf-8",
        )
        (stage / "DEBIAN/control").write_text(
            f"""Package: glidepad
Version: {VERSION}
Section: utils
Priority: optional
Architecture: {arch}
Maintainer: Glidepad contributors <contributors@example.invalid>
Depends: libc6 (>= {glibc}), libstdc++6, libgcc-s1, libx11-6, libxext6, libxrender1, libxtst6, libxft2, libxss1, libxcb1, libportaudio2, libfontconfig1, ca-certificates
Suggests: tesseract-ocr, mousepad, at-spi2-core
Description: Desktop assistant with voice and action review
 Inspect and approve each step proposed by your selected model.
""",
            encoding="utf-8",
        )
        # Builders can have umask 077. The installed app must work for regular users.
        stage.chmod(0o755)
        for item in stage.rglob("*"):
            if not item.is_symlink():
                item.chmod(
                    0o755 if item.is_dir() or item.stat().st_mode & 0o111 else 0o644
                )
        run("dpkg-deb", "--root-owner-group", "-Zgzip", "--build", stage, output)
    return output


def macos():
    app = DIST / "Glidepad.app"
    plist = app / "Contents/Info.plist"
    attrs = plistlib.loads(plist.read_bytes())
    attrs.update(
        CFBundleShortVersionString=VERSION,
        CFBundleVersion=VERSION,
        NSMicrophoneUsageDescription="Glidepad uses the microphone for dictation, live commands and voice interruption on this Mac.",
        NSHighResolutionCapable=True,
    )
    plist.write_bytes(plistlib.dumps(attrs))
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)
    output = DIST / f"Glidepad-{VERSION}-macos-{platform.machine()}.dmg"
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        run("ditto", app, Path(tmp) / app.name)
        (Path(tmp) / "Applications").symlink_to(
            "/Applications", target_is_directory=True
        )
        run(
            "hdiutil",
            "create",
            "-ov",
            "-format",
            "UDZO",
            "-volname",
            "Glidepad",
            "-srcfolder",
            tmp,
            output,
        )
    return output


def windows():
    compiler = (
        shutil.which("iscc")
        or Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6/ISCC.exe"
    )
    run(compiler, f"/DAppVersion={VERSION}", ROOT / "packaging/windows.iss")
    return DIST / f"Glidepad-{VERSION}-windows-x64.exe"


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    icon = app_icon()
    freeze(icon)
    if sys.platform == "linux":
        installer = linux(icon)
    elif sys.platform == "darwin":
        installer = macos()
    else:
        installer = windows()
    with installer.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    installer.with_name(installer.name + ".sha256").write_text(
        f"{digest}  {installer.name}\n", encoding="ascii"
    )
    print(f"Created {installer}")


if __name__ == "__main__":
    main()
