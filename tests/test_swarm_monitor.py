import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL))
import board
import monitor
sys.path.pop(0)


def task(alias="a", **changes):
    row = dict(id=alias, status="active", dispatch="d-" + alias, updated=100,
               idle=10, deadline=130, waits_for=[], stopReason=None)
    row.update(changes)
    return row


def report(*tasks, now=100):
    return monitor.diagnose(dict(closed=False, tasks=list(tasks)), now)


class Diagnosis(unittest.TestCase):
    def test_idle_heartbeat_and_hard_deadline(self):
        self.assertEqual(report(task())["next"], 110)
        missed = report(task(), now=110)
        self.assertEqual(missed["next"], 130)
        self.assertEqual([a["kind"] for a in missed["alerts"]], ["idle"])
        self.assertEqual(missed["alerts"], report(task(), now=115)["alerts"])
        self.assertEqual(report(task(updated=112), now=115)["alerts"], [])
        self.assertNotEqual(missed["alerts"][0]["key"],
                            report(task(updated=112), now=125)["alerts"][0]["key"])
        late = report(task(), now=140)
        self.assertEqual([a["kind"] for a in late["alerts"]], ["timeout"])
        self.assertIsNone(late["next"])
        self.assertIn("Exit unproven", late["alerts"][0]["message"])

    def test_only_cycle_members_and_one_notice_per_group(self):
        def waits(alias, *targets):
            return task(alias, status="blocked", waits_for=list(targets))
        rows = [waits("a", "b"), waits("b", "c"), waits("c", "a"),
                waits("d", "a"), waits("e", "e")]
        alerts = report(*rows)["alerts"]
        self.assertEqual([(a["kind"], a["task_ids"]) for a in alerts],
                         [("deadlock", ["a", "b", "c"]), ("deadlock", ["e"]), ("blocked", ["d"])])
        self.assertEqual(alerts, report(*reversed(rows))["alerts"])
        rows[0]["dispatch"] = "new"
        self.assertNotEqual(alerts[0]["key"], report(*rows)["alerts"][0]["key"])

    def test_settled_or_lost_members_do_not_hold_cycles_open(self):
        for state in ("done", "failed"):
            result = report(task("a", waits_for=["b"]),
                            task("b", status=state, waits_for=["a"]), now=100)
            self.assertFalse(result["alerts"])
            self.assertIsNone(report(task(status=state), now=200)["next"])
        for reason in ("lost", "exited", "unverifiable", "private note"):
            result = report(task(status="failed", stopReason=reason), now=200)
            self.assertIsNone(result["next"])
            alert, = result["alerts"]
            if reason == "exited":
                self.assertEqual(alert["kind"], "exited")
            else:
                self.assertIn("Exit unproven", alert["message"])
                self.assertIn("worker-show", alert["message"])
                self.assertNotIn("private note", alert["message"])

    def test_closed_and_invalid_deadlines(self):
        blocked = report(task(status="blocked", stopReason="start-blocked"), now=200)
        self.assertIn("timeout", [a["kind"] for a in blocked["alerts"]])
        self.assertEqual(monitor.diagnose(dict(closed=True, tasks=[task()]), 200),
                         dict(closed=True, alerts=[], next=None))
        with self.assertRaises(ValueError):
            report(task(idle=float("nan")))


class Timer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "run"
        # Both the board and its detached timer inherit a fake executable.
        # The test fixture has no route to a real Orca binary.
        cli = self.root.parent / "fake-orca"
        cli.write_text("""#!/bin/sh
echo "$*" >> calls
echo '{"ok": true}'
printf . > notified
""")
        cli.chmod(0o700)
        env = patch.dict(os.environ, ORCA_CLI_COMMAND=str(cli), PATH=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        with patch.object(board, "read_orca", return_value={"runId": "run_test"}):
            board.init(self.root, "run_test", 60)
        os.mkfifo(self.root / "notified")
        self.notice = os.open(self.root / "notified", os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, self.notice)
        self.children = []
        popen = subprocess.Popen

        def start(*args, **kwargs):
            child = popen(*args, **kwargs)
            self.children.append(child)
            self.addCleanup(self.cleanup_child, child)
            return child

        mock = patch.object(subprocess, "Popen", start)
        mock.start()
        self.addCleanup(mock.stop)

    @staticmethod
    def cleanup_child(child):
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=5)

    def add_member(self, age=0, wake=True):
        with board.edit(self.root, wake=wake) as doc:
            doc["members"]["a"] = dict(dispatch="d-a", task="t", state="active", waiting=[],
                                       updated=time.time() - age, model="test", host="local")

    def close(self):
        with board.edit(self.root) as doc:
            doc["closed"] = True

    def test_single_timer_wakes_for_update_and_exits_on_close(self):
        self.add_member()
        self.assertTrue(monitor.status(self.root)["armed"])
        board.state(self.root, "a", "blocked", "Needs review", dispatch="d-a")
        self.assertTrue(select.select([self.notice], [], [], 5)[0])
        self.close()
        timer, = self.children
        self.assertEqual(timer.wait(timeout=5), 0)
        self.assertFalse(monitor.status(self.root)["armed"])

    def test_real_deadline_and_deduplication_across_restart(self):
        self.add_member(age=59.75)
        self.assertEqual(self.children[0].wait(timeout=5), 0)
        self.assertFalse(monitor.status(self.root)["armed"])
        monitor.arm(self.root)
        self.assertEqual(self.children[1].wait(timeout=5), 0)
        self.assertEqual(os.read(self.notice, 100), b".")
        alert, = monitor.status(self.root)["alerts"]
        self.assertEqual(alert["kind"], "idle")
        self.assertEqual((self.root / "board.md").read_text().count(alert["message"]), 1)
        call, = (self.root / "calls").read_text().splitlines()
        self.assertIn("orchestration send", call)
        self.assertIn("--to run:run_test", call)
        self.assertIn("--type handoff", call)
        self.assertIn("--priority high", call)
        body, = self.root.glob("send-*/message.txt")
        self.assertEqual(body.read_text(), alert["message"])

    def test_lost_worker_warns_only_the_coordinator(self):
        self.add_member()
        board.state(self.root, "a", "blocked", "Lost contact", reason="lost", dispatch="d-a")
        self.assertEqual(self.children[0].wait(timeout=5), 0)
        self.assertIn("Exit unproven", (self.root / "board.md").read_text())
        call, = (self.root / "calls").read_text().splitlines()
        self.assertIn("--to run:run_test", call)
        self.assertEqual(board.snapshot(self.root)["members"]["a"]["state"], "blocked")

    def test_board_discards_stale_alert_after_heartbeat(self):
        self.add_member(age=120, wake=False)
        stale, = monitor.diagnose(board.monitor_snapshot(self.root))["alerts"]
        board.state(self.root, "a", "active", "Still working", dispatch="d-a")
        self.assertFalse(board.monitor_alert(self.root, **stale))
        self.close()
        self.assertEqual(self.children[0].wait(timeout=5), 0)
        self.assertFalse((self.root / "calls").exists())

    def test_interrupted_timer_rearms_on_the_same_board(self):
        self.add_member()
        self.cleanup_child(self.children[0])
        self.assertFalse(monitor.status(self.root)["armed"])
        monitor.arm(self.root)
        self.assertTrue(monitor.status(self.root)["armed"])
        self.close()
        self.assertEqual(self.children[1].wait(timeout=5), 0)

    def test_inspect_cli_is_read_only(self):
        before = set(self.root.iterdir())
        output = subprocess.check_output([sys.executable, "-B", SKILL / "monitor.py", "inspect", self.root])
        self.assertEqual(json.loads(output), monitor.status(self.root))
        self.assertEqual(set(self.root.iterdir()), before)

    def test_no_write_to_substituted_fifo(self):
        target = self.root / ".monitor.fifo"
        target.write_text("untouched")
        with self.assertRaises(ValueError):
            self.add_member()
        self.assertEqual(target.read_text(), "untouched")
        self.assertFalse(self.children)


if __name__ == "__main__":
    unittest.main()
