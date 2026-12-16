"""Optional Codex CLI planner for synthetic Glidepad benchmark frames."""

import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def step(request):
    """Use one fresh, read-only Codex session per observation."""
    state = request.copy()
    if state.pop("protocol") != 1:
        raise ValueError("Expected Glidepad protocol 1")
    rules = state.pop("instructions")
    frame = state.pop("png", None)
    if (frame is not None) == ("words_xy" in state):
        raise ValueError("Provide either a screenshot or OCR words")
    model = state.pop("model", None)
    prompt = (
        "Use only the supplied simulated screen and task. Do not call any tools.\n"
        + rules
        + "\n"
        + json.dumps(state)
    )
    cmd = [
        "codex",
        "-a",
        "never",
        "exec",
        "--sandbox",
        "read-only",
        "--ephemeral",
        "--skip-git-repo-check",
        "--ignore-user-config",
        "-c",
        'web_search="disabled"',
        "--json",
    ]
    for feature in (
        "shell_tool",
        "unified_exec",
        "apps",
        "plugins",
        "hooks",
        "multi_agent",
        "multi_agent_v2",
    ):
        cmd.extend(["--disable", feature])
    if model:
        cmd.extend(["--model", model])

    with tempfile.TemporaryDirectory() as work:
        if frame is not None:
            Path(work, "frame.png").write_bytes(base64.b64decode(frame, validate=True))
            cmd.append("--image=frame.png")
        result = subprocess.run(
            [*cmd, "-"],
            cwd=work,
            input=prompt,
            text=True,
            stdout=subprocess.PIPE,
            check=True,
            timeout=50,
        )

    answer = None
    for line in result.stdout.splitlines():
        item = json.loads(line).get("item")
        if item:
            if item["type"] == "agent_message":
                answer = item.get("text")
            elif item["type"] != "reasoning":
                raise ValueError("Unexpected tool use during benchmark")
    if not answer:
        raise ValueError("Codex returned no action")
    return json.loads(answer)  # Planner validates the action and coordinates.


if __name__ == "__main__":
    print(json.dumps(step(json.load(sys.stdin))))
