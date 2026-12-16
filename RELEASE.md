### Live voice

Choose **Connect model → Use desktop** and enable **Live voice**. Wait for Whisper to finish loading, focus the target app, then press and release **Ctrl+Shift+Space**. Say “Click File” and pause. Review the proposed click or say “Click Edit” to replace it. Say “stop” or press **Escape** to cancel. You can still use the original **Speak** button for draft dictation when Live voice is off.

“Scroll down” and “Scroll up” run locally without a confirmation. Clicks, typing, key presses and all model suggestions require **Approve once**. Nearby voices can trigger a new task while listening. A stop cannot undo earlier input or recall data already sent to the model.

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

The automated installer checks load the voice libraries, run the practice task and simulate a voice request and interruption without microphone or screen access. Live desktop control, microphone quality, keyboard layouts and model behavior depend on your setup. Keep sensitive tasks out of this preview.

[Setup and permissions](https://github.com/thetpmguy/glidepad#readme) · [Benchmarks](https://github.com/thetpmguy/glidepad/tree/main/benchmarks)
