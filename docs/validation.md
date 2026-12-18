# Desktop validation

Use an isolated desktop and a blank document. Keep the mouse and screen free of sensitive information. Stop and investigate if an input lands in a different window.

## Linux check for 0.5.0

The integration run used a network-isolated XFCE session, X11 at 1280 × 800, a maximized Mousepad document and an installed local speech model. The microphone source was replaced by generated English audio. The speech detector, recognizer, editor integration, focus checks and desktop input were real. A test driver operated the controls.

| Test | Observed result |
| --- | --- |
| Enable Hands-free under Settings and press Ctrl+Space from Mousepad with the bar hidden | The field received the typed request and returned focus to Mousepad |
| Type “Point to File”, then “Make the background green” | The pointer and label appeared beside File. The annotation changed color |
| Type “Click it” | The bar proposed a click. File opened after Approve once |
| Dismiss the menu and ask for “Type New voice controls.” | The editor inserted the first line, including its period |
| Request Enter and approve it | The insertion point moved to the second line |
| Feed “Please type hello world”, “Click File”, “Close menu”, pausing for each result | The editor inserted “Hello World”, opened File, then closed it |
| Feed “Press Enter”, then “Stop” | Review appeared, no newline was sent and the mic closed |
| Read the actual editor text after stopping | Exactly `New voice controls.\nHello World`, with one newline and no trailing newline |
| Send a spoken request to the included streaming example | The child reported multiple frames and nonzero speech samples. Its pointer appeared at screen center |

The [Linux recording](Glidepad-Desktop-Linux.mp4) shows the editor run. It includes synthetic speech, explanatory captions and the real waiting time. The separate stream check uses the example program, which always responds with a center marker.

## Repeat the checks

1. Install Mousepad, X-Resource, the accessibility service and Tesseract on a local X11 session. Launch the app from a terminal with `python -m glidepad` or use the installed app. Select **Enable**. Open **… → Settings** and check **Hands-free**. Save.
2. Hide the field with **Ctrl+Space**. Focus an empty Mousepad document. Press the same shortcut to bring the field back. Follow the table, using the microphone for the spoken commands. Wait until listening resumes between commands.
3. For a deterministic detector input, generate each phrase using FFmpeg's Flite source. For example, run `ffmpeg -f lavfi -i "flite=text='Press Enter':voice=slt" -ar 16000 -ac 1 -f s16le enter.raw`. Feed signed 16-bit audio in 320-sample frames with a short silent lead-in and at least a second of silence after the phrase. The [session tests](../tests/test_session.py) exercise the input boundary without requiring microphone hardware.
4. Run the [stream example](streaming.md) and inspect its reported frame and sample counts. Use a new document to test that manually changing windows before approval prevents an input.
5. Install the test extras and run the isolated suite as described in the [README](../README.md#development-and-validation). Run the [installer checks](../packaging/README.md) against the actual package.

## Scope

The tests cover specific requests, action validation, command interruption, model request formatting, stream transport, and desktop behavior in the stated configuration. Synthetic speech cannot predict accuracy for a microphone, accent or noisy room. The example adapter exercises a protocol and makes no inference. Installer smoke tests do not exercise system permissions, real microphones or live control on every OS. Screen matching and input guards do not guarantee that every action will land as intended.
