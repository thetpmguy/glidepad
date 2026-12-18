"""Offline stream check. No input, files, network or model required."""

import base64
import json
import sys

frames = samples = 0
for line in sys.stdin.buffer:
    event = json.loads(line)
    if event["type"] == "hello":
        assert event["protocol"] == 2
    elif event["type"] == "frame":
        frames += 1
        current = event["id"]
        width, height = event["size"]
    elif event["type"] == "audio":
        samples += len(base64.b64decode(event["pcm"], validate=True)) // 2
    elif event["type"] == "request":
        answer = {
            "op": "point",
            "x": width // 2,
            "y": height // 2,
            "text": f"Screen center · Frames {frames} · Audio samples {samples}",
        }
        print(
            json.dumps({"request": event["id"], "frame": current, "action": answer}),
            flush=True,
        )
