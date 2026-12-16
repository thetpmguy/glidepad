"""Start the desktop app from a PyInstaller windowed bootloader."""

import multiprocessing
import os
import sys


if __name__ == "__main__":
    multiprocessing.freeze_support()

    # No console is attached to the Windows GUI or macOS application bundle.
    # Some transcription/download libraries assume a writable stream.
    for stream in ("stdout", "stderr"):
        if getattr(sys, stream) is None:
            setattr(sys, stream, open(os.devnull, "w", encoding="utf-8"))

    from glidepad.__main__ import main

    if sys.platform == "darwin" and sys.argv[1:] == ["--self-test"]:
        # Load the frozen Quartz backend without creating a system event tap.
        from pynput.keyboard import GlobalHotKeys, Listener
        from Quartz import CGEventTapCreate

        if not all(map(callable, (GlobalHotKeys, Listener, CGEventTapCreate))):
            raise RuntimeError("The macOS global shortcut backend is unavailable")

    sys.exit(main())
