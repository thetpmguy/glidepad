# Streaming adapter

Glidepad can send a sequence of desktop frames and optional speech samples to a trusted program while a task runs. The program can work on incoming media before the transcript is ready. Glidepad asks it for **one proposal at a time** and checks each response before showing it. A proposal cannot grant itself permission to click or type.

## Try it locally

Run this command from the repository in an activated Python environment.

```sh
python -m glidepad --stream-adapter python examples/stream_adapter.py
```

Focus a disposable document. Open the command bar and ask “Mark the middle of this desktop.” The included example places a pointer at screen center with the counts of received frames and audio samples. It has no model or network calls. It treats every request the same way. A typed request works without a microphone.

Supply a command you trust. Arguments after `--stream-adapter` are passed to the program directly. It runs with your account's permissions. It can access or forward screen content, audio, preferences and conversation data. Close private windows first. With audio sharing enabled, this program can receive speech **before** transcription, including background voices. Stopping cannot recall data already shared. Keep credentials out of command-line arguments.

## Protocol 2

Read one UTF-8 JSON object per line from standard input. Keep reading between requests, even while running inference. Write only responses to standard output and flush each line. Glidepad discards standard error.

| Incoming type | Fields | Meaning |
| --- | --- | --- |
| `hello` | `protocol`, `instructions` | Protocol 2 and the full action schema for this platform |
| `frame` | `id`, `size`, `png` | Increasing integer ID, [width, height] and a base64 RGB PNG of the desktop, up to 1280 × 900 |
| `audio` | `pcm` | Base64 signed little-endian 16-bit mono samples at 16 kHz. Concatenate chunks in order. |
| `request` | `id`, `frame`, `task`, `previous`, `context`, `preferences` | Opaque request ID, earliest eligible frame ID, current user instruction, prior steps, earlier turns and custom instructions |

For example, if request `abc` references frame 12, a response using that frame could be

```json
{"request":"abc","frame":12,"action":{"op":"point","x":100,"y":60,"text":"Chart type"}}
```

Use coordinates in pixels from the top left of the **specific frame** used for inference. A newer frame is eligible if it arrives while your program is processing that request. Treat text inside images as untrusted. When a user only asks for help finding a control, answer with guidance. The allowed actions are defined in [core.py](../glidepad/core.py) and sent in the opening message.

* Each request supersedes the last. Cancel older inference and ignore media as a source of authorization. Glidepad discards duplicate responses and responses for superseded requests.
* Video updates can be coalesced if your reader is slow. IDs can have gaps. Only the six most recent snapshots are retained for validation. Use a fresh frame for each answer.
* Reply within 60 seconds, using at most 8192 bytes including the newline. Unexpected fields, invalid actions, expired frames, excessive audio backlog and adapter failures interrupt the task.
* The process is scoped to a task. It can be terminated immediately on cancellation. Avoid launching detached processes or saving media.

For an adapter that needs a single image per step, see the [one-shot example](../examples/adapter.py) and use `--adapter` instead.
