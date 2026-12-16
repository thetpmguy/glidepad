"""MCP stdio bridge. Approval runs in a separate main-thread Tk process."""

import io
import json
import secrets
import subprocess
import sys
import threading
import time

from PIL import Image

from .core import Desktop, png, preview, validate


def confirm(im, action=None):
    answer = subprocess.run(
        [sys.executable, "-m", "glidepad.bridge", "--review"],
        input=json.dumps(action).encode() + b"\n" + png(im),
        timeout=90,
        check=False,
        capture_output=True,
    )
    return answer.returncode == 0 and answer.stdout.strip() == b"approved"


def dialog():
    import tkinter as tk

    from PIL import ImageTk

    from .__main__ import BG, INK, button, describe

    a = json.loads(sys.stdin.buffer.readline())
    im = Image.open(io.BytesIO(sys.stdin.buffer.read()))
    root = tk.Tk()
    root.title("Glidepad  /  Harness request")
    root.configure(bg=BG, padx=16, pady=16)
    pic = preview(im, a)
    pic.thumbnail((720, 420))
    photo = ImageTk.PhotoImage(pic)
    tk.Label(root, image=photo).pack()
    tk.Label(
        root,
        text=describe(a) if a else "Share this screenshot with the connected harness?",
        wraplength=680,
        bg=BG,
        fg=INK,
        font=("Helvetica", 13),
    ).pack(pady=12)

    def yes():
        print("approved", flush=True)
        root.destroy()

    button(root, "Deny", root.destroy).pack(side="left")
    button(root, "Approve once", yes, True).pack(side="right")
    root.bind("<Escape>", lambda e: root.destroy())
    root.after(85000, root.destroy)
    root.mainloop()


class Session:
    def __init__(self):
        self.pending = None
        self.lock = threading.Lock()

    def observe(self):
        with self.lock:
            self.pending = None
            desktop = Desktop()
            im = desktop.capture()
            if not confirm(im):
                raise ValueError("User declined sharing")
            token = secrets.token_hex(16)
            self.pending = (token, time.monotonic(), desktop, im)
            return token, im

    def act(self, token, action):
        with self.lock:
            pending, self.pending = self.pending, None
            if not pending or pending[0] != token or time.monotonic() - pending[1] > 90:
                raise ValueError("Observe again")
            _, _, desktop, im = pending
            validate(action, im.size)
            if action["op"] in ("ask", "done"):
                raise ValueError("Expected a desktop action")
            if not confirm(im, action):
                raise ValueError("User declined action")
            time.sleep(0.45)
            desktop.commit(im, action)
            return "Input sent. Observe again to verify."


def main():
    from mcp.server.fastmcp import FastMCP
    from mcp.server.fastmcp import Image as MCPImage

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.SetProcessDPIAware()
    server = FastMCP("Glidepad")
    session = Session()

    @server.tool()
    def observe():
        """Ask the user to share a primary screen image and a single-use token."""
        token, im = session.observe()
        return [
            json.dumps({"token": token, "size": im.size}),
            MCPImage(data=png(im), format="png"),
        ]

    @server.tool()
    def act(token: str, action: dict) -> str:
        """Request one approved action. Use op click with image x,y, type with text, key with key (enter/tab/arrows/space/escape/backspace), or scroll with integer dy (-8 to 8, positive up)."""
        return session.act(token, action)

    server.run(transport="stdio")


if __name__ == "__main__":
    if "--review" in sys.argv:
        dialog()
    else:
        main()
