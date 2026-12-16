"""Minimal JSON protocol example. No desktop input or external network calls."""

import json
import sys

request = json.load(sys.stdin)
assert request["protocol"] == 1
print(
    json.dumps(
        {
            "op": "done",
            "text": f"Received {request['size'][0]} px screen. Adapter connected.",
        }
    )
)
