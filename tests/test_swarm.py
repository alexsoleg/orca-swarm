import copy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL))
import routes
import verify
sys.path.pop(0)


def model(name):
    return {"id": name, "efforts": [{"value": v} for v in ("medium", "high", "xhigh")]}


class Routing(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        win = dict(usedPercent=40, resetsAt=(self.now + 9000) * 1000, windowMinutes=10080)
        row = dict(updatedAt=self.now * 1000, weekly=win, session=None, status="ok")
        self.limits = {"codex": dict(row, provider="codex"),
                       "claude": dict(copy.deepcopy(row), provider="claude", fableWeekly=win.copy(),
                                      session=dict(win, windowMinutes=300))}
        self.catalogs = {"codex": list(map(model, ["gpt-6.2-sol", "gpt-6.10-sol", "gpt-6.3-astra"])),
                         "claude": list(map(model, ["sonnet", "claude-sonnet-5-5", "claude-opus-5-5",
                                                    "claude-haiku-5-5", "claude-fable-5-2"]))}

    def choose(self, role="code", count=1, isolated=True, busy=()):
        return routes.select(role, count, "codex", self.limits, self.catalogs, self.now, isolated, busy)

    def test_latest_and_reserve(self):
        self.catalogs["codex"].append(dict(model("gpt-7-sol"), disabled=True))
        a, b = self.choose(count=2)["workers"]
        self.assertEqual([a["model"], b["model"]], ["claude-sonnet-5-5", "gpt-6.10-sol"])
        self.assertEqual([a["weeklyMargin"], b["weeklyMargin"]], [40, 30])
        self.assertEqual(b["session"], "unknown")
        self.limits["claude"]["weekly"]["usedPercent"] = 65
        self.assertEqual(self.choose()["workers"][0]["agent"], "codex")

    def test_roles(self):
        for role, expected in (("read", "haiku"), ("fable", "fable"), ("review", "opus"), ("plan", "opus")):
            self.assertIn(expected, self.choose(role)["workers"][0]["model"])
        self.assertIn("astra", self.choose("review", isolated=False)["workers"][0]["model"])
        self.assertEqual(len(self.choose("read", count=2)["workers"]), 2)

    def test_isolation_and_busy(self):
        workers = self.choose(count=2, isolated=False)["workers"]
        self.assertEqual([w["agent"] for w in workers], ["codex", "codex"])
        self.assertEqual(self.choose(count=2, busy=["claude", "codex"])["deferred"], 2)
        self.assertEqual(self.choose("fable", isolated=False)["workers"], [])

    def test_windows(self):
        claude = self.limits["claude"]
        claude["fableWeekly"]["usedPercent"] = 80
        self.assertFalse(self.choose("fable")["workers"])
        self.assertTrue(self.choose("read")["workers"])
        claude["session"]["usedPercent"] = 80
        self.assertFalse(self.choose("read")["workers"])
        self.limits["codex"]["monthly"] = dict(claude["weekly"], usedPercent=70)
        self.assertFalse(self.choose()["workers"])

    def test_inactive_session_does_not_hide_weekly_quota(self):
        row = self.limits["claude"]
        for idle in (None, dict(usedPercent=0, resetsAt=None, windowMinutes=300)):
            with patch.dict(row, session=idle):
                self.assertEqual(self.choose("read")["workers"][0]["session"], "unknown")
                with patch.dict(row["weekly"], usedPercent=80):
                    self.assertFalse(self.choose("read")["workers"])
                with patch.dict(row, fableWeekly=None):
                    self.assertFalse(self.choose("fable")["workers"])
        with patch.dict(row, session=dict(usedPercent=1, resetsAt=None)):
            self.assertFalse(self.choose("read")["workers"])
        with patch.dict(self.limits["codex"], session=dict(usedPercent=0, resetsAt=None)):
            self.assertFalse(self.choose("code", isolated=False)["workers"])
        del row["session"]
        self.assertFalse(self.choose("read")["workers"])

    def test_bad_readings(self):
        row = self.limits["claude"]
        for field, value in (("status", "error"), ("provider", "codex"), ("session", {}),
                             ("updatedAt", (self.now - 901) * 1000), ("updatedAt", float("nan"))):
            with patch.dict(row, {field: value}):
                self.assertFalse(self.choose("read")["workers"])
        for field, value in (("usedPercent", -1), ("usedPercent", True), ("usedPercent", float("nan")),
                             ("windowMinutes", 300), ("resetsAt", self.now * 1000)):
            with patch.dict(row["weekly"], {field: value}):
                self.assertFalse(self.choose("read")["workers"])

    def test_no_effort_downgrade(self):
        self.catalogs["codex"][1]["efforts"] = []
        self.assertEqual([w["agent"] for w in self.choose(count=2)["workers"]], ["claude", "claude"])
        del self.catalogs["claude"]
        self.assertFalse(self.choose()["workers"])

    def test_receipt_identity(self):
        plan = self.choose(count=2)
        slot = {k: plan["workers"][0][k] for k in ("agent", "model", "effort")}
        result = dict(state="ready", stage="input_accepted", taskId="t", dispatchId="d", runId="r",
                      effects=[dict(kind="worktree", id="w")], launch=dict(requested=slot, effective=slot.copy()))
        def check(agent="claude"):
            return verify.receipt(plan, dict(ok=True, result=result), "r", "w", agent)
        self.assertEqual(check()["dispatch"], "d")
        with self.assertRaises(ValueError):
            check("codex")
        for change in (dict(runId="other"), dict(effects=[]), dict(stage="starting"), dict(dispatchId="")):
            with patch.dict(result, change), self.assertRaises(ValueError):
                check()
        for change in (dict(model="other"), dict(effort="low")):
            with patch.dict(result["launch"]["effective"], change), self.assertRaises(ValueError):
                check()

class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        verify.git("init", "--quiet")
        Path("code").write_text("baseline\n")
        verify.git("add", "code")
        verify.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                   "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "base")
        verify.git("-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "--detach", "swarm-check")
        os.chdir("swarm-check")

    def test_isolation_and_release(self):
        verify.isolate()
        self.assertTrue(verify.guarded())
        Path("code").write_text("new\n")
        sha = verify.fingerprint()
        verify.isolate(release=True)
        self.assertFalse(verify.CONFIG.exists())
        self.assertEqual(sha, verify.fingerprint())

    def test_preserve_edits(self):
        verify.isolate()
        verify.CONFIG.write_text("{}")
        with self.assertRaises(ValueError):
            verify.isolate(release=True)
        self.assertEqual(verify.CONFIG.read_text(), "{}")

    def test_avoid_symlink(self):
        Path(".claude").symlink_to("..", target_is_directory=True)
        with self.assertRaises(ValueError):
            verify.isolate()
        self.assertFalse(Path("../settings.json").exists())

    def test_untracked(self):
        with self.assertRaises(ValueError):
            verify.fingerprint()
        Path("new").write_text("data\n")
        with self.assertRaises(ValueError):
            verify.fingerprint()
        verify.git("add", "-N", "new")
        self.assertEqual(len(verify.fingerprint()), 64)

    def test_gate_requires_passing_review_and_unchanged_code(self):
        Path("code").write_text("v2\n")
        sha = verify.fingerprint()
        cmd = [sys.executable, "-B", "-c", "pass"]
        self.assertEqual(verify.gate("PASS", sha, cmd), sha)
        with self.assertRaises(ValueError):
            verify.gate("REJECT", sha, cmd)
        with self.assertRaises(subprocess.CalledProcessError):
            verify.gate("PASS", sha, cmd[:-1] + ["raise SystemExit(1)"])
        with self.assertRaises(ValueError):
            verify.gate("PASS", sha, cmd[:-1] + ["open('code', 'w').write('v3')"])
        with self.assertRaises(ValueError):
            verify.gate("PASS", sha, cmd)


if __name__ == "__main__":
    unittest.main()
