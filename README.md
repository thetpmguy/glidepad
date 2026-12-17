# Glidepad

A desktop assistant you can steer by voice. Choose **Hands-free**, focus a supported editor and press **Ctrl+Shift+Space**. Say “Please type hello world”, pause, then “Click File”. Stay in your document and say “stop” when you finish. For other tasks you can connect your own model and review each action. This is an independent, MIT-licensed prototype inspired by OpenAI Skydive.

[Download installers](https://github.com/thetpmguy/glidepad/releases) · [Watch the 29-second Linux demo](docs/Glidepad-Hands-Free-Linux.mp4) · [Build from source](#run-from-source) · [Benchmarks](benchmarks/README.md) · [MIT license](LICENSE)

![Practice task with the proposed click circled](preview.png)

## Try it

Open [Releases](https://github.com/thetpmguy/glidepad/releases), expand **Assets**, and choose your platform. The installers include Python and the voice libraries.

| Platform | Download | Open |
| --- | --- | --- |
| Windows x64 | `.exe` | Run the installer and launch Glidepad from Start. |
| Apple silicon Mac | `.dmg` | Drag Glidepad to Applications. |
| Ubuntu or Debian x64 | `.deb` | Open in the software installer. Use X11 for desktop control. |

These preview builds are unsigned on Windows and ad hoc signed without notarization on macOS. If your OS blocks installation, try the source version. [Build and verification details](packaging/README.md).

Choose **Try example**, then **Approve once** for each of the two checkboxes. Practice uses a scripted picture. With voice stop off it requires no key, screenshot, microphone or mouse control.

### Hands-free

The [Linux demo](docs/Glidepad-Hands-Free-Linux.mp4) uses synthetic speech to type in Mousepad, open and close the File menu, and cancel a pending Enter key press.

1. Choose **Hands-free** on the main screen. Read the prompt and enable it. No model server or API key is needed. The first setup downloads Whisper base. If prompted to install voice packages, choose Hands-free again after installation.
2. Open a blank document in a supported editor. Put the cursor in the document and release **Ctrl+Shift+Space**. Use Control on Mac. The microphone is on only during a session.
3. Say one command in English, then pause until the small banner says **Listening** again. Try the following in order.

| Say | Result |
| --- | --- |
| “Please type hello world” | Inserts the words directly at the cursor |
| “Move left” | Moves the cursor left |
| “Click File” | Opens the editor’s File menu |
| “Close menu” | Dismisses the menu |
| “Press Enter” | Shows a preview and waits for **Approve once** |
| “Stop” | Cancels any pending input and turns off the microphone |

**Where it works** — Mousepad on Linux X11 with AT-SPI and X-Resource, Apple TextEdit on macOS, and classic System32 Notepad on Windows. Use one display. Modern Windows Notepad is unsupported for automatic input. Windows menu clicks require 100% scaling. Menu names must match the English titles. On Debian or Ubuntu you can install `mousepad at-spi2-core`. On macOS allow Microphone, Accessibility, Screen Recording and Input Monitoring if requested. Start a new session after changing documents.

**What runs automatically** — Short single-line dictation (up to 120 characters), movement keys, and named menu titles are limited to verified editors. Glidepad checks the focused app and document before input and between characters. It avoids automatically replacing selected text. An explicit “scroll up” or “scroll down” still works under the pointer across apps. These direct commands use local speech recognition and desktop checks. Screen comparisons can miss small changes. Dictation can mishear words or drop sentence punctuation. Use a disposable document and keep private data out of voice tasks.

**When Glidepad asks** — Tab, Enter, Backspace, longer text, numbers and some sensitive phrases go to review. If a destination cannot be verified, Glidepad requests review or skips the command. With a connected model, other tasks can share the request and selected screen context. Every model action needs **Approve once**, even in Hands-free. A voice command cannot approve one. With no model, unsupported requests do nothing. To review every click and keystroke, use **Live voice** with Hands-free off.

**How to stop** — Say “stop”, press Escape, repeat the shortcut or click Stop. Hands-free listens for up to two minutes, with 25 seconds of idle time between commands. A new utterance interrupts a pending action. Nearby speech can activate commands. Stopping cannot undo an input already sent.

### Run from source

1. Install Python 3.11 or 3.12 from [python.org](https://www.python.org/downloads/) with Tk. Unzip the project.
2. Open **Start.bat** on Windows or **Start.command** on macOS. Linux users can run `sh Start.command` with Python Tk, venv, and X11 installed. The first launch downloads dependencies into a private environment in the project folder. On macOS, if Finder blocks the unsigned script, review it and run `sh Start.command` in the project directory.

## Use your own screen

Choose **Connect model**. For Ollama, install [Ollama](https://ollama.com/) and run `ollama pull gemma3:4b` first. For OpenAI or OpenRouter enter your API key. **Custom** accepts a Chat Completions base URL including its API version and a model name. The model must follow the JSON action instructions. Under **What the model sees**, choose how to share information.

| Mode | Shared with the model | Best for |
| --- | --- | --- |
| Screen image | Task, screen image and prior steps | Visual controls and icons |
| Screen text | Task, OCR words, coordinates and prior steps | Text-only models |
| Task only | Your instruction and a fixed prompt | Explicit commands such as “Open Budget and click Print” |

The last two modes require [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) on PATH. OCR can miss icons or expose private text in screen text mode. **Task only** uses OCR locally to match unique, single-word labels. It asks for help when a label is missing or ambiguous. It cannot verify the outcome or see which field has focus. Review each action. The **llama.cpp (local)** preset selects this mode. [Local model setup](benchmarks/local-model.md).

Choose **Use desktop**. Open a disposable test document, type “Click the File menu”, then **Start**. Focus the target window within three seconds. Each approved action sends one input, waits briefly and checks the screen again. Stop or Escape in the Glidepad window cancels further suggestions. Each run ends after at most 12 inputs. Model completion messages are self-reported. If it asks a question, edit your instruction and start again.

Use one monitor. macOS needs Screen Recording and Accessibility permissions. Windows and macOS are experimental. Linux desktop control requires X11. Screen scaling, animated windows, focus changes and keyboard layouts can affect input.

### Live voice

1. Choose **Connect model**, select the model and sharing mode, then **Use desktop**. Enable **Live voice**. The first setup downloads Whisper base with the microphone off. If you started from source, accept the optional voice packages and enable Live voice again once installed.
2. On a Mac, open **System Settings → Privacy & Security**. Allow Microphone, Accessibility, Screen Recording and, if requested, Input Monitoring for Glidepad. For a source launch, check the permissions for your terminal. Reopen the app after permission changes.
3. Focus a disposable document or a long page. Press and release **Control + Shift + Space** together. Use the Control key on Mac. When “Listening” appears, say “Scroll down” and pause. You can also choose **Talk** and focus the target app.
4. Try “Click File” in a text editor. Glidepad starts planning when you pause for about 0.7 seconds. Check the preview, then choose **Approve once**. To change the task instead, say a complete replacement like “Click Edit”. New speech interrupts the pending step before transcription finishes.
5. Say “stop”, press **Escape**, repeat the shortcut, or select **Stop** to end the session. Press the shortcut again to start another. Uncheck **Live voice** to turn off the global shortcut and return to draft dictation.

An explicit standalone “scroll up” or “scroll down” runs locally under the pointer. The app checks the screen and sends one scroll without model access or a confirmation click. With Hands-free off, clicks, typing and key presses require approval. **All model suggestions require on-screen approval in either mode.** Voice cannot approve a step. Mac sessions also check the foreground app before sharing the screen or sending input.

Whisper transcribes on your device. Glidepad keeps audio in memory and sends the transcript and your selected screen context to the configured model for planning. A correction is a new task with a fresh screen and no previous action history. Background speech can interrupt a task or start a replacement. Keep private windows closed and avoid sensitive requests. The shortcut also reaches the focused app.

The microphone runs only during a session, including while a proposal awaits review. With Hands-free off, listening ends after 12 seconds without an initial command, a 30-second utterance, two minutes in total, a microphone failure, or the end of a task. Stop cannot undo inputs or recall a request already sent to a provider.

### Stop when you speak

Check **Stop when I speak** before starting. Try it with the practice checklist first. When the red target appears, say “stop” or any short phrase. The pending step disappears. You can edit your request and start again.

Glidepad checks 20 ms audio frames locally and stops after six consecutive frames classified as speech. It listens only during the task, including approval and the hidden countdown. Background voices or noise can trigger it. The detector does not transcribe or save audio. Uncheck the option to stop using the microphone between dictations. A lost audio stream stops the task too. Already issued input can take effect and a request already in progress may still reach the provider. The separate MCP server uses its own manual approvals.

### Speak instead of typing

Select **Speak** in desktop mode and accept the optional download when using the launchers. For manual setup run `.venv/bin/python -m pip install ".[voice]"` in this folder (Windows uses `.venv\Scripts\python.exe`). Linux also needs PortAudio, usually libportaudio2. Restart, connect a model, click **Speak**, then **Finish**. Check the transcript before starting. Audio capture stops after 30 seconds. Whisper base downloads on first use and transcribes on your machine.

### Harness support

* **MCP** — install `.[mcp]` the same way. Register the absolute path to `.venv/bin/glidepad-mcp` (Windows `.venv\Scripts\glidepad-mcp.exe`) as a local stdio server. The harness calls `observe` to request a screenshot, then `act` with the returned token and one action. Both require separate local approval. A token expires after 90 seconds and is consumed on the first attempt.
* **Bring your own program** — run `.venv/bin/python -m glidepad --adapter .venv/bin/python examples/adapter.py` for a local connectivity check. Replace the command after --adapter with your trusted executable and its arguments. Per step it receives one JSON document on stdin with protocol, instructions, task, model, previous actions, size and base64 PNG in png. It has 60 seconds to print one action to stdout. See [the action schema](glidepad/core.py). This lets you wrap other model APIs or agent frameworks.

## Trust and limitations

Choosing Start or starting a Live voice session authorizes the data sharing described above until the run ends. Command adapters receive your screenshot, task and previous actions. Close private windows first. The app keeps keys in memory. External providers and harnesses may retain data. Adapter executables run with your user permissions. Only use trusted ones.

Review each step carefully. The screen comparison can miss small changes and cannot guarantee focus. Typing, clicking and pressing Enter can have lasting consequences. Stop cannot undo an approved input or recall a request. Avoid sensitive accounts, terminals, credentials and payments. Live voice and voice stop are off by default. Hands-free is also off by default. Only the local commands described above can skip review.

## How well does it work?

[Run the benchmark](benchmarks/README.md) with a model endpoint or your own harness. It checks actual saved state across four tasks on two layouts. It counts false completion claims, unsafe actions and wrong changes.

In a [local Qwen2.5-1.5B-Instruct Q4_K_M test](benchmarks/local-model.md), **Task only completed 6/8** simulated tasks. Screen text completed 1/8. We developed the label approach after viewing the first results, so this is an exploratory comparison on a narrow task set. Both draft tasks needed help in label mode.

The task-specific OCR control completed 8/8 simulated tasks. The control that always claimed success scored 0/8. [Replaying the same 28 scripted actions](comparison/README.md) through Glidepad and skydive-linux gave both command decoders 8/8. That comparison isolates command handling. It does not measure model quality or live desktop performance.

## Development

Install with `python -m pip install -e ".[mcp]"` in a virtual environment. Run `python -m unittest discover -s tests`. Run desktop tests only on a disposable X server with `GLIDEPAD_ISOLATED=1 xvfb-run -a python -m unittest discover -s tests`. These tests send real input. CI covers simulated provider replies, MCP stdio, action checks, practice and X11 mouse input. Live provider accuracy and microphone quality need separate evaluation.

Contributions are welcome. Include a reproducible example, OS, model and a regression test. Keep private screenshots and keys out of reports.
