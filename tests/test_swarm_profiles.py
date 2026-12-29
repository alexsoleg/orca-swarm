"""Exercise additional Orca worker IDs without starting an agent or contacting a provider."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import routes
sys.path.pop(0)


def slots(**roles):
    return {"quota": "slots", "roles": roles or {"code": {}}}


class Profiles(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        home = patch.object(Path, "home", return_value=Path(self.home.name))
        home.start()
        self.addCleanup(home.stop)
        wsl = patch.dict(os.environ, WSL_DISTRO_NAME="")  # Keep the desktop quota bridge out.
        wsl.start()
        self.addCleanup(wsl.stop)
        self.file = Path.home() / ".config/orca-swarm/config.json"
        self.file.parent.mkdir(parents=True)
        self.data = {"agents": {"editor-x": slots(), "reviewer": slots(code={}, review={})}}
        self.write()
        self.installed = [dict(id="editor-x"), dict(id="reviewer"), dict(id="unused")]
        self.catalog = []
        self.calls = []
        self.board = Mock()
        self.board.snapshot.return_value = {"members": {}}
        self.account_error = ValueError("unavailable")

    def write(self):
        self.file.write_text(json.dumps(self.data))

    def orca(self, *args):
        self.calls.append(args)
        if args[:2] == ("agent", "installed"):
            return dict(agents=self.installed)
        if args[:2] == ("agent", "models"):
            return dict(agent=args[3], models=self.catalog)
        if args[:2] == ("account", "list"):
            raise self.account_error
        raise AssertionError(args)

    def plan(self, *args, role="code"):
        argv = ["routes.py", role, "--coordinator", "custom-chair", "--tasks", "a", "b", *args]
        output = io.StringIO()
        with patch.object(routes, "orca", self.orca), patch.object(routes, "current_repo", return_value="repo"), \
                patch.dict(sys.modules, board=self.board), patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(output):
            rc = routes.main()
        doc = json.loads(output.getvalue())
        self.assertEqual(rc, 0 if doc["workers"] else 2)
        return doc

    def test_explicit_and_personal_profiles(self):
        self.assertEqual(set(routes.load_config(None)["agents"]), set(self.data["agents"]))
        multi = routes.load_config(ROOT / "agents.example.json")
        self.assertEqual(len(multi["agents"]), 4)
        self.file.unlink()
        self.assertEqual(routes.load_config(None)["agents"],
                         routes.load_config(ROOT / "codex-claude.json")["agents"])
        self.file.write_text('{"agents":{},"agents":{}}')
        with self.assertRaises(ValueError):
            routes.load_config(None)

    def test_assignments_use_native_defaults_without_model_or_account_probe(self):
        plan = self.plan("--assign", "a=reviewer", "--assign", "b=editor-x")
        self.assertEqual([(w["agent"], w["task"]) for w in plan["workers"]],
                         [("reviewer", "a"), ("editor-x", "b")])
        self.assertEqual(len(self.calls), 1)
        for w in plan["workers"]:
            self.assertEqual((w["model"], w["effort"], w["margin"], w["quotaSource"]),
                             (None, None, None, "slots"))

    def test_bad_assignments_fail(self):
        for args in [("--assign", "a=unused"), ("--assign", "c=reviewer"),
                     ("--assign", "b=editor-x", "--assign", "b=reviewer"),
                     ("--busy", "reviewer", "--assign", "a=reviewer"),
                     ("--agent", "unknown"), ("--agent", "editor-x", "--assign", "a=reviewer")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.plan(*args)

    def test_capacity_and_disabled_workers(self):
        self.installed[0]["enabled"] = False
        plan = self.plan("--assign", "a=editor-x")
        self.assertEqual([w["task"] for w in plan["workers"]], ["b"])
        self.assertEqual(plan["deferredTasks"], ["a"])
        self.assertEqual(plan["assignments"], {"a": "editor-x"})
        self.assertEqual(self.plan("--agent", "editor-x")["workers"], [])
        self.assertEqual(len(self.plan(role="review")["workers"]), 1)

    def test_deferred_assignment_survives_replanning(self):
        self.board.snapshot.return_value = dict(members={}, deferredAgents={"a": "reviewer"})
        self.assertEqual(self.plan("--board", "fixture")["workers"][0]["agent"], "reviewer")
        self.assertEqual(self.plan("--board", "fixture", "--assign", "a=editor-x")["assignments"],
                         {"a": "editor-x"})
        with self.assertRaises(ValueError):
            self.plan("--board", "fixture", "--agent", "editor-x")

    def test_explicit_model_and_effort_never_fall_back(self):
        spec = dict(model="vendor/pkg:latest", effort="high")
        self.data["agents"]["editor-x"] = slots(code=spec)
        self.write()
        for row in (None, dict(id=spec["model"]), dict(id=spec["model"], hidden=True),
                    dict(id=spec["model"], efforts=[dict(value="low")])):
            self.catalog = [row] if row else []
            self.assertEqual(self.plan("--agent", "editor-x")["workers"], [])
        self.catalog = [dict(id=spec["model"], efforts=[dict(value="high")])]
        worker, = self.plan("--agent", "editor-x")["workers"]
        self.assertEqual((worker["model"], worker["effort"]), (spec["model"], "high"))
        self.catalog *= 2
        self.assertFalse(self.plan("--agent", "editor-x")["workers"])

    def test_unavailable_metered_quota_never_turns_into_slots(self):
        self.data["agents"]["reviewer"]["quota"] = "metered"
        self.write()
        plan = self.plan("--assign", "a=reviewer")
        self.assertEqual([w["agent"] for w in plan["workers"]], ["editor-x"])
        self.assertEqual(plan["deferredTasks"], ["a"])
        self.assertIn("reviewer", plan["skipped"])

    def test_desktop_bridge_only_for_desktop_managed_accounts(self):
        self.data["agents"]["reviewer"]["quota"] = "metered"
        self.write()
        bridge = Mock(limits=Mock(return_value={}))
        for error, used in ((routes.OrcaError("x", "accounts_managed_by_desktop"), True),
                            (routes.OrcaError("x", "other"), False), (routes.OrcaError("x"), False),
                            (ValueError("x"), False)):
            bridge.limits.reset_mock()
            self.account_error = error
            with self.subTest(error=error, code=getattr(error, "code", None)), \
                    patch.dict(sys.modules, wsl_quota=bridge):
                plan = self.plan("--assign", "a=reviewer")
                self.assertIn("reviewer", plan["skipped"])
                self.assertEqual(bridge.limits.call_args_list, [unittest.mock.call(["reviewer"])] if used else [])

    def test_orca_error_keeps_only_the_cli_error_code(self):
        def run(stdout, returncode=1):
            proc = Mock(stdout=stdout, returncode=returncode)
            with patch.object(routes.subprocess, "run", return_value=proc), self.assertRaises(routes.OrcaError) as caught:
                routes.orca("account", "list")
            self.assertNotIn("Settings", str(caught.exception))
            return caught.exception.code
        body = dict(ok=False, error=dict(code="accounts_managed_by_desktop", message="Settings"))
        self.assertEqual(run(json.dumps(body)), "accounts_managed_by_desktop")
        for stdout in ("", "[]", json.dumps(dict(ok=False)), json.dumps(dict(ok=False, error="x")),
                       json.dumps(dict(ok=False, error=dict(code=3)))):
            with self.subTest(stdout=stdout):
                self.assertIsNone(run(stdout))

    def test_invalid_profiles(self):
        for data in ({}, {"--apply": slots()}, {"claude": slots()}, {"codex": slots()},
                     {"custom": slots(code={"effort": "high"})}, {"other": slots(code={"model": "--host"})},
                     {"x": slots(code={"family": "astra"})}, {"x": slots(fable={})},
                     {"x": slots(bad={})}, {"x": {"roles": {"code": {}}}}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                routes.settings({"agents": data})

    def test_advisor_role_and_isolation_cover_other_clients(self):
        with self.assertRaises(ValueError):
            routes.settings({"agents": {"editor-x": slots(review={"model": "claude-fable-5-2"})}})
        self.data["agents"] = {"claude-agent-teams": slots()}
        self.installed.append({"id": "claude-agent-teams"})
        self.write()
        self.assertFalse(self.plan()["workers"])
        self.assertTrue(self.plan("--claude-isolated")["workers"])

    def test_implicit_limits_come_from_bundled_profile(self):
        with patch.dict(routes.DEFAULTS, maxWorkers=2, marginPerWorker=11, perProvider={"codex": 1}):
            config = routes.settings({})
            self.assertEqual((config["maxWorkers"], config["marginPerWorker"], config["perProvider"]["codex"]),
                             (2, 11, 1))

    def test_date_is_not_a_minor_release(self):
        catalog = [dict(id="claude-opus-4-20250514"), dict(id="claude-opus-4-1")]
        self.assertEqual(routes.latest(catalog, "claude", "opus", None), "claude-opus-4-1")
