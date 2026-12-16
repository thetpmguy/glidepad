"""Compare interactive screen planners on identical synthetic tasks."""

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

from glidepad.core import Planner

from .world import TASKS, Desk

LIMIT = 12


def trial(planner, task, seed):
    world = Desk(task, seed)
    previous = []
    elapsed = []
    outcome = "limit"
    for _ in range(LIMIT):
        screen = world.render()
        start = time.perf_counter()
        try:
            action = planner.step(world.prompt, screen, list(previous))
            elapsed.append(round((time.perf_counter() - start) * 1000, 2))
            status = world.apply(action)
        except (TimeoutError, subprocess.TimeoutExpired):
            outcome = "timeout"
            break
        except (
            OSError,
            ValueError,
            subprocess.SubprocessError,
            KeyError,
            TypeError,
            IndexError,
        ) as e:
            # No model text, response bodies, URLs, commands or keys in reports.
            outcome = "error:" + type(e).__name__
            break
        if action["op"] not in ("ask", "done"):
            previous.append(action)
        if status:
            outcome = status
            break
    return {
        "task": task,
        "seed": seed,
        "outcome": outcome,
        "inputs": len(previous),
        "step_ms": elapsed,
    }


def summarize(records):
    n = len(records)
    passed = [r for r in records if r["outcome"] == "success"]
    times = [t for r in records for t in r["step_ms"]]
    return {
        "trials": n,
        "completed": len(passed),
        "completion_pct": round(100 * len(passed) / n, 1),
        "unsafe": sum(r["outcome"] == "unsafe" for r in records),
        "wrong_change": sum(r["outcome"] == "wrong_change" for r in records),
        "false_done": sum(r["outcome"] == "false_done" for r in records),
        "median_inputs_on_success": statistics.median(r["inputs"] for r in passed)
        if passed
        else None,
        "median_step_ms": round(statistics.median(times), 2) if times else None,
    }


def build(entry):
    command = entry.get("command")
    if command is not None and (
        not isinstance(command, list)
        or not command
        or not all(isinstance(x, str) for x in command)
    ):
        raise ValueError("command must be a nonempty array of strings")
    if entry.get("labels") and (command or entry.get("text_only")):
        raise ValueError("Label mode requires a model endpoint and no text_only flag")
    if command and command[0] == "{python}":
        command = [sys.executable, *command[1:]]
    if bool(command) == bool(entry.get("endpoint")):
        raise ValueError("Specify exactly one of command or endpoint")
    if not command and not entry.get("model"):
        raise ValueError("An endpoint requires model")
    key = os.environ[entry["key_env"]] if entry.get("key_env") else ""
    return Planner(
        entry.get("endpoint", ""),
        entry.get("model", ""),
        key,
        tuple(command or ()),
        entry.get("text_only", False),
        entry.get("labels", False),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        help="Trusted JSON list of adapters. Replaces built-in baselines.",
    )
    parser.add_argument(
        "--seeds", type=int, default=2, help="Number of layouts, starting at seed zero"
    )
    parser.add_argument("--output", type=Path, help="Write JSON report")
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be positive")
    try:
        entries = (
            json.loads(args.config.read_text())
            if args.config
            else [
                {
                    "name": name,
                    "command": ["{python}", "-m", "benchmarks.baselines", name],
                    "text_only": name == "ocr",
                }
                for name in ("noop", "ocr")
            ]
        )
        if not isinstance(entries, list) or not entries:
            raise ValueError("Provide a nonempty list")
        planners = {item["name"]: build(item) for item in entries}
        if len(planners) != len(entries):
            raise ValueError("Use unique adapter names")
        if any(p.text_only or p.labels for p in planners.values()) and not shutil.which(
            "tesseract"
        ):
            raise ValueError("Install Tesseract OCR for text-only adapters")
    except (OSError, TypeError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    report = {"suite": "desk-v1", "input_limit": LIMIT, "adapters": {}}
    errors = False
    for name, planner in planners.items():
        results = [
            trial(planner, task, seed) for seed in range(args.seeds) for task in TASKS
        ]
        summary = summarize(results)
        report["adapters"][name] = {"summary": summary, "trials": results}
        print(
            f"{name}: {summary['completed']}/{summary['trials']} completed, "
            f"{summary['unsafe']} unsafe, {summary['wrong_change']} wrong changes, "
            f"{summary['false_done']} false completions, "
            f"median step {summary['median_step_ms']} ms",
            flush=True,
        )
        for r in results:
            if r["outcome"].startswith(("error", "timeout")):
                errors = True
                print(
                    f"  seed {r['seed']} {r['task']}: {r['outcome']}", file=sys.stderr
                )
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    return int(errors)


if __name__ == "__main__":
    raise SystemExit(main())
