# Glidepad

**Control your desktop by voice or typing.** Ask “Point to File” to see where a menu is, then “Click it” to open it. A floating command bar stays over the app you're using. Basic commands run locally. Connect a model or a trusted program for more complex tasks.

[Download installers](https://github.com/thetpmguy/glidepad/releases) · [Watch the Linux test](docs/Glidepad-Desktop-Linux.mp4) · [Build from source](#run-from-source) · [Adapter guide](docs/streaming.md) · [Benchmarks](benchmarks/README.md) · [MIT license](LICENSE)

![Glidepad pointing at the File menu in Mousepad on Linux](preview.png)

## Get started

Open [Releases](https://github.com/thetpmguy/glidepad/releases) and choose the **0.5.0** preview or newer. Unfold **Assets**. Earlier versions use a different window.

| Computer | File | Setup |
| --- | --- | --- |
| Apple silicon Mac | `.dmg` | Drag Glidepad to Applications. In System Settings → Privacy & Security, allow Screen Recording, Accessibility, Input Monitoring and, for voice, Microphone when prompted. Reopen after changes. |
| Windows x64 | `.exe` | Run the installer and launch from Start. |
| Debian or Ubuntu x64 | `.deb` | Use the software installer. Choose X11 and install `mousepad at-spi2-core tesseract-ocr` for the examples. |

The Windows build is unsigned. The Mac build is ad hoc signed without notarization. Your operating system may block a preview installer. [Build and verification details](packaging/README.md).

1. Open a disposable document. Launch Glidepad and select **Enable**. Close private windows before making requests. Use a single display.
2. Click the **Control computer** field at the top of your screen. Type **Point to File** and press Return. Hover over an annotation to dismiss it, or type **Clear the pointer**.
3. Try **Type hello world**. Check the destination and select **Approve once**. Focus returns to the document. To change a pending step, start typing another request in the bar or speak again.
4. Select the **microphone** to speak. First use downloads a local speech model. Wait for **Listening**, speak one command in English and pause. A draft can appear while you speak. Short verified menu hints may appear early. Desktop input waits for the complete command.
5. To end a task, click the square **Stop** button, say **Stop**, or tap Escape twice within a second. Stop closes the mic and clears conversation context. It cannot undo prior input or recall a request already sent.

### Controls

| Control | Effect |
| --- | --- |
| Ctrl+Space | Hide the bar or bring it back to type in the current app. Use Control on Mac. |
| Mic or Command+D on Mac, Ctrl+D elsewhere | Switch voice on or off while the field has focus |
| Drag the bar | Dock at the top left, center or right |
| Hover and select **×** | Hide the bar and cancel active work. The app keeps running. |
| Hover and select **…** or right-click | Open the menu for settings, a new conversation or quitting |
| Escape while editing | Clear the current draft |

If a shortcut conflicts with another app, choose an alternative in **Settings**. Global shortcuts can also reach the focused app. Settings, keys and conversation history are held in memory for this launch.

### Commands to try

| Request | Result |
| --- | --- |
| “Point to File” | Mark the menu using the editor's native coordinates or a unique visible label |
| “Make the background green” | Recolor a visible annotation |
| “Click it” | Find the last locally marked label again and preview a click |
| “Highlight Save As” | Outline a unique matching label using local OCR |
| “Please type hello world” | Insert text in the active document |
| “Select all” or “Undo” | Review an editing shortcut |
| “Press Enter” | Wait for on-screen approval |
| “Stop” | Discard pending input, stop listening and leave the bar available |

Install [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) on PATH for visual label matching outside supported menus. OCR can miss controls or misread text. A missing or ambiguous match can go to a connected planner under your selected sharing mode.

### Hands-free

For direct editor commands, open **… → Settings**. Enable **Allow desktop input** and **Hands-free**, then **Save**. To only receive guidance, switch off **Allow desktop input**. Action speed controls the pace of clicks, drags and typing. Choose Deliberate, Balanced or Fast.

Hands-free allows short single-line text, cursor movement and some named menus in a verified document. Use Mousepad on Linux X11 with AT-SPI and X-Resource, Apple TextEdit, or classic System32 Notepad. Windows menu clicks need 100% display scaling. Modern Windows Notepad is unsupported for automatic typing. **Scroll up** and **Scroll down** operate under the pointer across apps. Enter, hotkeys, OCR clicks and all model actions still need manual approval. Speech cannot approve a step.

Microphone sessions end after two minutes. Nearby voices can trigger actions. Dictation can mishear words and strip final punctuation. Focus checks, pointer checks and screen comparisons can miss changes. Review proposals carefully. Keep sensitive accounts, terminals, payments, credentials and private data out of tasks. If you change documents or windows, stop and begin a new request.

## Connect a model

Open **… → Settings → Provider**. Choose Ollama, llama.cpp, OpenRouter or **Custom**. Custom accepts a Chat Completions base URL including its API version, a model name and optionally a key. Use HTTPS for remote endpoints. The model must follow the [JSON action instructions](glidepad/core.py). For Ollama, install [Ollama](https://ollama.com/) and run `ollama pull gemma3:4b` first.

| Mode | Data sent to the model |
| --- | --- |
| Local commands only | No model requests. Dictation runs locally after setup. |
| Screen image | Request, screenshot, instructions, recent model turns and previous actions |
| Screen text | Request, local OCR words and coordinates, instructions, recent model turns and previous actions |
| Task only | Request and a fixed prompt. Local OCR matches single-word targets. |

The last two modes require Tesseract. Task only cannot inspect the outcome, use conversation history or reliably identify the focused field. [Local model setup](benchmarks/local-model.md).

The model can answer, ask a question, point, highlight, leave a note or propose an action. Follow up in the same window by voice or text. A correction cancels the prior proposal. Up to six recent model turns can accompany your next request. Each approved input is followed by a fresh observation, with up to 12 inputs per task. Verify the actual result even if the model reports success. External services may retain data.

## Run from source

Install Python 3.11 or 3.12 with Tk. Unzip the project and open **Start.bat** on Windows or **Start.command** on Mac. On Linux run `sh Start.command` with Python Tk, venv, X11 and libportaudio2 available. On macOS, grant the terminal permissions if prompted. The launcher creates a project environment. Accept the optional voice package download when using the mic.

For manual installation from the repository root, activate a virtual environment and run

```sh
python -m pip install -e ".[voice,mcp]"
python -m glidepad
```

Use `python -m glidepad --practice` to open the earlier guided checklist and practice window. The [older Linux demo](docs/Glidepad-Hands-Free-Linux.mp4) shows that interface.

### Integrate a harness

* **Streaming** — run `python -m glidepad --stream-adapter python examples/stream_adapter.py` for a local connection test. A trusted program can receive live screen frames and speech samples before the final transcript, including speech that becomes a local command. This opt-in path requires a separate program implementing the [stream protocol](docs/streaming.md).
* **Per step** — run `python -m glidepad --adapter python examples/adapter.py`. Each step passes a JSON document on stdin with protocol, instructions, task, model, previous actions, size and base64 PNG. Optional fields include context and preferences. Print one valid action to stdout within 60 seconds.
* **MCP** — register the absolute path to the installed `glidepad-mcp` executable as a local stdio server. Approve `observe` for a screenshot, then review `act` for a single input using the returned token. Tokens expire after 90 seconds and are consumed on the first attempt. This separate bridge uses the original action set.

Adapters run with your account permissions. Only use programs you trust. The included streaming example demonstrates transport and annotations. Model performance depends on your chosen implementation.

## Development and validation

Run `python -m unittest discover -s tests` in the environment above. For GUI and input tests use **only a disposable X server** with `GLIDEPAD_ISOLATED=1 xvfb-run -a python -m unittest discover -s tests`. These tests send real input. Installer checks include `--self-test`, `--test-bar` and `--test-practice`. [Desktop test procedure](docs/validation.md).

[Run the benchmark](benchmarks/README.md) to compare saved state across simulated tasks. The [historical local model evaluation](benchmarks/local-model.md) completed 6/8 in Task only mode and 1/8 in screen text mode on the initial layouts. These results describe a small exploratory simulation. The [decoder replay](comparison/README.md) measures command decoding separately.

Contributions are welcome. Include the OS, model, reproducible steps and a regression test. Keep screenshots of private data and credentials out of reports.
