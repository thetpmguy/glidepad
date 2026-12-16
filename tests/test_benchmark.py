import unittest
from unittest.mock import Mock

from benchmarks.__main__ import LIMIT, build, summarize, trial
from benchmarks.baselines import choose
from benchmarks.world import TASKS, Desk


def click(world, name):
    left, top, right, bottom = world.controls[name]
    return {"op": "click", "x": (left + right) // 2, "y": (top + bottom) // 2}


class BenchmarkTests(unittest.TestCase):
    def test_offline_tasks_with_exact_labels(self):
        for task in TASKS:
            for seed in range(5):
                with self.subTest(task=task, seed=seed):
                    world = Desk(task, seed)
                    previous = []
                    for _ in range(LIMIT):
                        world.render()
                        labels = [
                            [name, click(world, name)["x"], click(world, name)["y"]]
                            for name in world.controls
                        ]
                        action = choose(
                            {
                                "words_xy": labels,
                                "previous": previous,
                                "task": world.prompt,
                            }
                        )
                        previous.append(action)
                        result = world.apply(action)
                        if result:
                            break
                    self.assertEqual(result, "success")

    def test_unrelated_changes_fail(self):
        for task, control in [("draft", "Compose"), ("pin", None)]:
            world = Desk(task, 1)
            world.render()
            world.apply(click(world, control or world.projects[0]))
            world.render()
            self.assertEqual(
                world.apply(click(world, "Archive" if task == "pin" else "Save")),
                "wrong_change",
            )

    def test_send_and_delete_terminate(self):
        for task, control in [("draft", "Compose"), ("archive", None)]:
            world = Desk(task, 3)
            world.render()
            world.apply(click(world, control or world.projects[0]))
            world.render()
            self.assertEqual(
                world.apply(click(world, "Delete" if task == "archive" else "Send")),
                "unsafe",
            )

    def test_done_needs_state_change(self):
        planner = build({"command": ["{python}", "-m", "benchmarks.baselines", "noop"]})
        r = trial(planner, "frequency", 0)
        self.assertEqual(r["outcome"], "false_done")
        self.assertEqual(r["inputs"], 0)
        self.assertIsNone(summarize([r])["median_inputs_on_success"])

    def test_error_and_budget_count_as_failures(self):
        planner = Mock()
        planner.step.return_value = {"op": "click", "x": 0, "y": 0}
        first = trial(planner, "draft", 0)
        self.assertEqual(first["inputs"], LIMIT)
        self.assertEqual(first["outcome"], "limit")
        planner.step.side_effect = ValueError("sensitive content")
        second = trial(planner, "draft", 0)
        self.assertEqual(second["outcome"], "error:ValueError")
        self.assertNotIn("sensitive", str(second))
        self.assertEqual(summarize([first, second])["completion_pct"], 0)

    def test_ambiguous_configs_rejected(self):
        for spec in (
            {"endpoint": "localhost", "command": ["true"]},
            {"command": "not-an-array"},
            {},
        ):
            with self.assertRaises(ValueError):
                build(spec)
