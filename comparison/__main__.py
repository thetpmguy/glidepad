"""Replay scripted desktop actions through JSON and a pinned external parser."""

import argparse
import hashlib
import json
import platform
from pathlib import Path
import subprocess
import sys
import types

import PIL

from benchmarks.baselines import choose
from benchmarks.world import Desk, SIZE, TASKS
from glidepad.core import ocr, validate

REVISION = "77289c7704402a43969a4729503c250cef0c689d"
SHA256 = "ac8366b11723b25ed3e852d06410f333e4640970a0cf219067294ee518ba7d2a"


def load_parser(path):
    # Only the reviewed standalone stdlib parser. No package initialization,
    # import from the checkout, network calls or input drivers.
    source = path.read_bytes()
    if hashlib.sha256(source).hexdigest() != SHA256:
        raise ValueError(
            "Unexpected parser digest. Check revision and LF line endings."
        )
    name = "_comparison_dsl"
    module = types.ModuleType(name)
    sys.modules[name] = module
    exec(compile(source, str(path), "exec"), module.__dict__)
    return module


def trace(task, seed):
    world = Desk(task, seed)
    actions = []
    for _ in range(12):
        request = {
            "task": world.prompt,
            "previous": actions,
            "words_xy": ocr(world.render()),
        }
        action = choose(request)
        if action["op"] in ("ask", "done"):
            break
        actions.append(action)
        if world.apply(action):
            break
    return actions


def json_step(action):
    wire = json.dumps(action, separators=(",", ":")) + "\n"
    return wire, validate(json.loads(wire), SIZE)


def dsl_step(action, dsl):
    # Normalize scroll direction and map a tap to explicit press and release.
    match action:
        case {"op": "click", "x": x, "y": y}:
            wire = f"move {x},{y}\nclick\n"
        case {"op": "type", "text": text}:
            wire = f'text "{text}"\n'
        case {"op": "key", "key": key}:
            wire = f"key_hold {key}\nkey_release {key}\n"
        case {"op": "scroll", "dy": dy}:
            wire = f"scroll {-dy}\n"
        case _:
            raise ValueError("Unsupported trace action")
    commands, tail = dsl.parse_stream("", wire)
    if tail:
        raise ValueError("Incomplete command")
    match commands:
        case [dsl.Move(x=x, y=y, relative=False), dsl.Click(button="left", count=1)]:
            out = {"op": "click", "x": round(x), "y": round(y)}
        case [dsl.Text(value=value)]:
            out = {"op": "type", "text": value}
        case [dsl.KeyHold(keys=down), dsl.KeyRelease(keys=up)] if down == up:
            out = {"op": "key", "key": down}
        case [dsl.Scroll(dy=dy, dx=0)]:
            out = {"op": "scroll", "dy": -dy}
        case _:
            raise ValueError("Unexpected command sequence")
    return wire, out


def replay(task, seed, actions, decode):
    world = Desk(task, seed)
    result = {"outcome": "incomplete", "matched": 0, "lines": 0, "bytes": 0}
    for expected in actions:
        world.render()
        try:
            wire, decoded = decode(expected)
            result["lines"] += wire.count("\n")
            result["bytes"] += len(wire.encode())
            result["matched"] += decoded == expected
            status = world.apply(decoded)
        except ValueError:
            result["outcome"] = "rejected"
            break
        if status:
            result["outcome"] = status
            break
    return result


def compare(dsl, seeds):
    paths = {"glidepad": json_step, "external-parser": lambda a: dsl_step(a, dsl)}
    rows = []
    for seed in range(seeds):
        for task in TASKS:
            actions = trace(task, seed)
            row = {"task": task, "seed": seed, "actions": len(actions)}
            for name, decoder in paths.items():
                row[name] = replay(task, seed, actions, decoder)
            rows.append(row)
    summary = {}
    for name in paths:
        runs = [r[name] for r in rows]
        summary[name] = {
            "completed": sum(r["outcome"] == "success" for r in runs),
            "trials": len(rows),
            "expected": sum(r["actions"] for r in rows),
            **{
                field: sum(r[field] for r in runs)
                for field in ("matched", "lines", "bytes")
            },
        }
    return {
        "scope": "Action replay with the same scripted OCR decisions, no live agent",
        "external-parser": REVISION,
        "python": platform.python_version(),
        "pillow": PIL.__version__,
        "ocr": subprocess.check_output(
            ["tesseract", "--version"], text=True
        ).splitlines()[0],
        "summary": summary,
        "trials": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dsl", type=Path, help="Path to the pinned external dsl.py")
    parser.add_argument("--seeds", type=int, default=2)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("Use at least one seed.")
    print(json.dumps(compare(load_parser(args.dsl), args.seeds), indent=2))


if __name__ == "__main__":
    main()
