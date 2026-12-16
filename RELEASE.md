### Hands-free voice

Choose **Hands-free** directly on the main screen. Let Whisper finish loading, open a blank document, then press and release **Ctrl+Shift+Space**. No API key or model server is needed.

Say “Please type hello world”, wait for **Listening**, then “Click File” and “Close menu”. The editor stays visible. Say “stop” or press Escape to end the session. You can keep speaking for up to two minutes, with a 25-second idle timeout between requests.

* Automatic editor commands are limited to short text, cursor movement and verified menu titles. Use Mousepad on Linux X11 with AT-SPI and X-Resource, Apple TextEdit, or classic System32 Notepad (100% scaling for menus). Modern Windows Notepad is unsupported for automatic input. Use English commands and one monitor.
* Explicit scroll requests work under the pointer. Other actions, including Enter and every model proposal, require manual approval or are skipped. Use **Live voice** with Hands-free off if you prefer to review all typing and clicks.
* Nearby speech can trigger actions. Keep private information out of commands. A stop cannot undo input or recall data already sent to a provider.

On Mac, use the Control key. In **System Settings → Privacy & Security**, check Microphone, Accessibility, Screen Recording and, if requested, Input Monitoring. Reopen Glidepad after changing permissions.

### Practice first

Start with **Try example**. Review the highlighted click and choose **Approve once**. You can complete the practice checklist without a model or desktop permissions.

### Pick your download

* **Windows x64** — run the `.exe` installer.
* **Apple silicon Mac** — open the `.dmg` and drag Glidepad to Applications.
* **Debian or Ubuntu x64** — open the `.deb` with your software installer. Use an X11 session for desktop control.

These preview builds are unsigned on Windows and ad hoc signed on macOS, without Apple notarization. The OS may block installation. Use the source launchers if needed. The adjacent SHA-256 files let you check download integrity.

### Use it with your model

Choose **Connect model** to use Ollama, OpenAI, OpenRouter or a compatible endpoint. Choose **Task only** to send just your instruction and match single-word controls using local Tesseract. Other modes share screen data and task history. Close private windows first. Use **Speak** for local dictation (first use downloads Whisper base). **Stop when I speak** listens locally during a task and cancels on detected speech, including background voices. It cannot reverse earlier input.

The automated installer checks load the voice libraries, run the practice task and simulate a voice request, interruption, hands-free typing and an Enter approval prompt without microphone or screen access. Live desktop control, microphone quality, keyboard layouts and model behavior depend on your setup. Keep sensitive tasks out of this preview.

[Setup and permissions](https://github.com/thetpmguy/glidepad#readme) · [Benchmarks](https://github.com/thetpmguy/glidepad/tree/main/benchmarks)
