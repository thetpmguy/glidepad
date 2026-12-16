# Glidepad

A desktop assistant you can steer one click at a time. Type a task or dictate it, check the suggested action, then approve or stop. This is an independent, MIT-licensed prototype inspired by OpenAI Skydive.

![Practice task with the proposed click circled](preview.png)

## Try it

1. Install Python 3.11 or 3.12 from [python.org](https://www.python.org/downloads/) with Tk. Unzip the project.
2. Open **Start.bat** on Windows or **Start.command** on macOS. Linux users can run `sh Start.command` with Python Tk, venv, and X11 installed. The first launch downloads dependencies into a private environment in the project folder. On macOS, if Finder blocks the unsigned script, review it and run `sh Start.command` in the project directory.
3. Choose **Try example**, then **Approve once** for each of the two checkboxes. Practice uses a scripted picture. It requires no key, screenshot, microphone or mouse control.

## Use your own screen

Choose **Connect model**. For Ollama, install [Ollama](https://ollama.com/) and run `ollama pull gemma3:4b` first. For OpenAI or OpenRouter enter your API key. **Custom** accepts a Chat Completions base URL including its API version and a model name. The model must follow the JSON action instructions. Select text-only mode if you have Tesseract on PATH and want to send locally extracted words and coordinates instead of pixels. OCR misses icons and can still reveal sensitive text.

Choose **Use desktop**. Open a disposable test document, type “Click the File menu”, then **Start**. Focus the target window within three seconds. Each approved action sends one input, waits briefly and checks the screen again. Stop or Escape in the Glidepad window cancels further suggestions. Each run ends after at most 12 inputs. Model completion messages are self-reported. If it asks a question, edit your instruction and start again.

Use one monitor. macOS needs Screen Recording and Accessibility permissions. Windows and macOS are experimental. Linux desktop control requires X11. Screen scaling, animated windows, focus changes and keyboard layouts can affect input.

### Speak instead of typing

Select **Speak** in desktop mode and accept the optional download when using the launchers. For manual setup run `.venv/bin/python -m pip install ".[voice]"` in this folder (Windows uses `.venv\Scripts\python.exe`). Linux also needs PortAudio, usually libportaudio2. Restart, connect a model, click **Speak**, then **Finish**. Check the transcript before starting. Audio capture stops after 30 seconds. Whisper base downloads on first use and transcribes on your machine.

### Harness support

* **MCP** — install `.[mcp]` the same way. Register the absolute path to `.venv/bin/glidepad-mcp` (Windows `.venv\Scripts\glidepad-mcp.exe`) as a local stdio server. The harness calls `observe` to request a screenshot, then `act` with the returned token and one action. Both require separate local approval. A token expires after 90 seconds and is consumed on the first attempt.
* **Bring your own program** — run `.venv/bin/python -m glidepad --adapter .venv/bin/python examples/adapter.py` for a local connectivity check. Replace the command after --adapter with your trusted executable and its arguments. Per step it receives one JSON document on stdin with protocol, instructions, task, model, previous actions, size and base64 PNG in png. It has 60 seconds to print one action to stdout. See [the action schema](glidepad/core.py). This lets you wrap other model APIs or agent frameworks.

## Trust and limitations

Start authorizes sharing each observation, task and previous actions with your selected provider until the run ends. Close private windows first. The app keeps keys in memory. External providers and harnesses may retain data. Adapter executables run with your user permissions. Only use trusted ones.

Review each step carefully. The screen comparison can miss small changes and cannot guarantee focus. Typing, clicking and pressing Enter can have lasting consequences. Stop cannot undo an approved input or recall a request. Avoid sensitive accounts, terminals, credentials and payments. There is no continuous listening or unattended mode.

## Development

Install with `python -m pip install -e ".[mcp]"` in a virtual environment. Run `python -m unittest discover -s tests`. Run desktop tests only on a disposable X server with `GLIDEPAD_ISOLATED=1 xvfb-run -a python -m unittest discover -s tests`. These tests send real input. CI covers simulated provider replies, MCP stdio, action checks, practice and X11 mouse input. Live provider accuracy and microphone quality need separate evaluation.

Contributions are welcome. Include a reproducible example, OS, model and a regression test. Keep private screenshots and keys out of reports.
