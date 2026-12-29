import json
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL))
import metrics
sys.path.pop(0)


class Metrics(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = patch.dict(os.environ, HOME=temp.name)
        home.start()
        self.addCleanup(home.stop)
        self.root = Path(temp.name)
        self.db = self.root / ".local/state/orca-swarm/pieces-metrics/runs.json"

    def call(self, cmd, at=10):
        with patch.object(metrics.time, "time", return_value=at):
            return metrics.run(cmd.split())

    def start(self, extra="", at=10):
        return self.call("start --kind review --shape parallel " + extra, at)

    def finish(self, key, at, extra="", result="accepted", count=0):
        return self.call(f"finish {key} --outcome {result} --reworks 1 --issues 2 "
                         f"--dispatches {count} " + extra, at)

    def test_opt_in_and_state(self):
        self.assertEqual(self.start(), "disabled")
        self.assertFalse(self.db.parent.exists())
        self.call("enable")
        key = self.start()
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.db.parent.stat().st_mode & 0o777, 0o700)
        self.call("candidate " + key, 18)
        with self.assertRaises(ValueError):
            self.call("candidate " + key, 19)
        with self.assertRaises(ValueError):
            self.finish(key, 17)
        self.finish(key, 23)
        with self.assertRaises(ValueError):
            self.finish(key, 24)
        self.call("disable")
        saved = self.db.read_bytes()
        self.assertEqual(self.start(), "disabled")
        self.assertEqual(self.db.read_bytes(), saved)
        group = self.call("report")["groups"][0]
        self.assertEqual(group["reviewAndFixMedianSeconds"], 5)
        self.assertEqual(group["observedWorkerTokens"], {})
        self.assertFalse(self.call("report")["comparisons"])

    def test_read_only_snapshot(self):
        self.call("enable")
        self.start()
        lock = self.db.parent / ".lock"
        lock.unlink()
        with patch.object(metrics.board, "atomic", side_effect=AssertionError):
            self.assertEqual(self.call("status"), "enabled")
            self.assertEqual(self.call("report")["runs"], 1)
        self.assertFalse(lock.exists())

    def test_local_git_and_permissions(self):
        (self.root / ".git").mkdir()
        with self.assertRaises(ValueError):
            self.call("enable")
        self.assertFalse(self.db.exists())
        (self.root / ".git").rmdir()
        self.db.parent.mkdir(parents=True, mode=0o755)
        self.db.parent.chmod(0o755)
        with self.assertRaises(ValueError):
            self.call("enable")

    def test_dedup_partial_privacy_and_errors(self):
        self.call("enable")
        key = self.start()
        row = dict(agent="codex", model="secret-model", runId="run-123", taskId="secret",
                   rootDispatchId="hidden", status="measured", source="codex.turn_token_usage",
                   inputTokens=10, outputTokens=4, totalTokens=14, cachedInputTokens=4, reasoningTokens=2)
        a, b = [self.root / name for name in ("a", "b")]
        a.write_text(json.dumps({"dispatches": {"hidden": row}}))
        b.write_text(json.dumps({"dispatches": {"hidden": dict(row, taskId="other")}}))
        with self.assertRaises(ValueError):
            self.finish(key, 15, f"--usage {a} --usage {b}", count=1)
        with self.assertRaises(ValueError):
            self.finish(key, 15, f"--usage {a}")
        self.finish(key, 15, f"--usage {a} --usage {a}", count=2)
        with self.assertRaises(ValueError):
            self.call(f"total {key} --meter claude --tokens 20")
        group = self.call("report")["groups"][0]
        self.assertEqual(group["coverage"]["partial"], 1)
        self.assertEqual(group["observedDispatches"], 1)
        self.assertEqual(group["observedWorkerTokens"], {"codex": 14})
        for text in ("hidden", "secret", "run-123", str(self.root)):
            self.assertNotIn(text, self.db.read_text())

    def test_meters_remain_separate_within_and_between_runs(self):
        self.call("enable")
        row = dict(model="model", runId="r", taskId="t", rootDispatchId="x",
                   status="measured", inputTokens=10, outputTokens=4, totalTokens=14)
        records = {agent: dict(row, agent=agent, source=source)
                   for agent, source in metrics.usage.SOURCES.items()}
        for i, batch in enumerate([{"codex": records["codex"]}, {"claude": records["claude"]}, records]):
            key = self.start()
            file = self.root / str(i)
            file.write_text(json.dumps({"dispatches": batch}))
            self.finish(key, 17, f"--usage {file}", count=len(batch))
        group = self.call("report")["groups"][0]
        self.assertEqual(group["observedWorkerTokens"], {"codex": 28, "claude": 28})
        with self.assertRaises(ValueError):
            self.call(f"total {key} --meter codex --tokens 100")

    def test_explicit_matched_pair(self):
        self.call("enable")
        first = self.start("--mode direct --pair new")
        with self.assertRaises(ValueError):
            self.start("--pair " + first)
        self.finish(first, 30)
        with self.assertRaises(ValueError):
            self.start("--scope study --pair " + first, 31)
        other = self.start("--pair " + first, 32)
        self.finish(other, 47)
        self.assertIsNone(self.call("report")["comparisons"][0]["medianTimeSavedPct"])
        self.call("match " + first)
        self.call(f"total {first} --meter codex --tokens 100")
        self.assertIsNone(self.call("report")["comparisons"][0]["medianTokensSavedPct"])
        self.call(f"total {other} --meter codex --tokens 130")
        pair = self.call("report")["comparisons"][0]
        self.assertEqual((pair["medianTimeSavedPct"], pair["medianTokensSavedPct"]), (25, -30))
        with self.assertRaises(ValueError):
            self.start("--pair " + first, 50)

    def test_fails_and_incompatible_meters(self):
        self.call("enable")
        key = self.start("--pair new")
        self.finish(key, 11, result="failed")
        self.finish(self.start("--mode direct --pair " + key, 12), 14)
        with self.assertRaises(ValueError):
            self.call("match " + key)
        a = self.start("--pair new")
        self.finish(a, 16)
        b = self.start("--mode direct --pair " + a, 17)
        self.finish(b, 23)
        self.call("match " + a)
        for run, meter in [(a, "codex"), (b, "claude")]:
            self.call(f"total {run} --meter {meter} --tokens 110")
        result = self.call("report")["comparisons"][0]
        self.assertEqual((result["excludedOrPending"], result["comparableTokenPairs"]), (1, 0))
        self.assertIsNone(result["medianTokensSavedPct"])
