"""Transparent reference adapters. These are task-specific scripts, not models."""

import json
import re
import sys


def choose(request):
    task = request["task"]
    n = len(request["previous"])
    if task.startswith("In Compose"):
        subject, body = re.findall(r'"([^"]+)"', task)
        plan = [
            "Compose",
            "Subject",
            {"op": "type", "text": subject},
            {"op": "key", "key": "tab"},
            {"op": "type", "text": body},
            "Save",
        ]
    elif task.startswith("In Preferences"):
        plan = ["Preferences", task.split()[3], "Apply"]
    else:
        name = re.search(r"open (\w+)", task, re.IGNORECASE)[1]
        plan = (
            [name, "Pin"]
            if task.startswith("Open")
            else [{"op": "scroll", "dy": -3}, name, "Archive"]
        )
    if n < len(plan):
        target = plan[n]
        if isinstance(target, dict):
            return target
        for word, x, y in request["words_xy"]:
            if word.lower() == target.lower():
                return {"op": "click", "x": x, "y": y}
    return {"op": "ask", "text": "Could not locate the next control."}


if __name__ == "__main__":
    request = json.load(sys.stdin)
    action = (
        choose(request)
        if sys.argv[1] == "ocr"
        else {"op": "done", "text": "No action."}
    )
    print(json.dumps(action))
