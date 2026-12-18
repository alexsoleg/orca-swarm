from collections import Counter
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL))
import routes
sys.path.pop(0)


NOW = 1800000000
PROJECT = "github:example/demo"
REMOTE = "server-id"


def usage(agent, used=10):
    window = dict(usedPercent=used, resetsAt=(NOW + 3600) * 1000, windowMinutes=10080)
    return dict(provider=agent, status="ok", weekly=window, updatedAt=NOW * 1000, session=None)


def model(name):
    return dict(id=name, efforts=[dict(value="high"), dict(value="xhigh")])


class Waves(unittest.TestCase):
    def setUp(self):
        self.limits = {p: usage(p) for p in routes.PROVIDERS}
        self.models = dict(codex=[model("gpt-6.3-sol"), model("gpt-6.3-astra")],
                           claude=[model("claude-sonnet-5-5"), model("claude-opus-5-5")])

    def plan(self, count=10, *, config=None, role="code", **kwargs):
        return routes.select(role, count, "codex", self.limits, self.models, NOW, True,
                             config=routes.settings(config or {}), **kwargs)

    def test_wave_ceiling_and_independent_pieces(self):
        tasks = ["parser", "tests", "docs", "ui", "schema"]
        plan = self.plan(count=4, tasks=tasks)
        self.assertEqual([(w["slot"], w["task"]) for w in plan["workers"]],
                         list(enumerate(tasks[:4], 1)))
        self.assertEqual((plan["requested"], plan["deferred"], plan["deferredTasks"]), (5, 1, ["schema"]))
        self.assertEqual(len(self.plan(tasks=tasks[:2])["workers"]), 2)
        self.assertEqual(len(self.plan(role="review")["workers"]), 1)
        self.assertEqual(len(self.plan(role="plan")["workers"]), 1)
        for kwargs in (dict(tasks=["dup", "dup"]), dict(tasks=["Parser", "parser"]),
                       dict(tasks=["a b"]), dict(count=0)):
            with self.assertRaises(ValueError):
                self.plan(**kwargs)

    def test_user_count_includes_earlier_waves(self):
        busy = {"a": dict(state="active", agent="codex", host="local")}
        for limit, allowed in ((1, 0), (2, 1), (None, 2)):
            self.assertEqual(len(self.plan(count=limit, tasks=["b", "c"], members=busy)["workers"]), allowed)

    def test_measured_tie_break_only(self):
        self.limits["claude"] = usage("claude", 20)
        members = {p: dict(state="done", role="code", agent=p, host="local", usage="measured", totalTokens=n)
                   for p, n in (("claude", 10), ("codex", 5))}
        self.assertEqual(self.plan(count=1, members=members)["workers"][0]["agent"], "codex")
        cfg = json.loads((SKILL / "agents.example.json").read_text())
        mixed = self.plan(count=1, config=cfg, members=members)
        self.assertEqual(mixed["measuredTieBreak"], {"claude": 10, "codex": 5})
        self.assertEqual(mixed["workers"][0]["agent"], "codex")
        cfg["agents"]["other"] = dict(quota="metered", roles=dict(code={}))
        self.limits["other"] = usage("other", 20)
        self.models["other"] = []
        self.assertEqual(self.plan(count=1, config=cfg, members=members)["workers"][0]["agent"], "codex")
        members["codex"]["usage"] = "partial"
        self.assertEqual(self.plan(count=1, members=members)["workers"][0]["agent"], "claude")

    def test_global_provider_and_tightest_window(self):
        self.assertEqual(Counter(w["agent"] for w in self.plan()["workers"]), {"codex": 3, "claude": 3})
        self.assertEqual(len(self.plan(config=dict(maxWorkers=4))["workers"]), 4)
        self.limits["codex"]["session"] = dict(usedPercent=54, resetsAt=(NOW + 90) * 1000)
        self.limits["claude"]["monthly"] = dict(usedPercent=72, resetsAt=(NOW + 90) * 1000)
        self.assertEqual([w["agent"] for w in self.plan()["workers"]], ["codex"])
        cfg = dict(maxWorkers=10, marginPerWorker=4, perProvider=dict(codex=5, claude=1))
        self.assertEqual(Counter(w["agent"] for w in self.plan(config=cfg)["workers"]),
                         {"codex": 4, "claude": 1})
        self.limits["codex"]["usageMetadata"] = dict(attemptedAccount="private", readingAccount="other")
        self.assertFalse(self.plan(busy=["claude"])["workers"])
        self.assertNotIn("private", json.dumps(self.plan()))

    def test_code_distributes_work_even_with_unequal_margins(self):
        self.limits["codex"] = usage("codex", used=60)  # exactly one slot
        self.assertEqual([w["agent"] for w in self.plan(count=3)["workers"]],
                         ["claude", "codex", "claude"])
        self.assertEqual([w["agent"] for w in self.plan(count=3, busy=["codex"])["workers"]],
                         ["claude", "claude", "claude"])
        cfg = {"hosts": {"local": dict(providers=["claude"]), REMOTE: dict(providers=["codex"])}}
        targets = {h: ("repo", self.models) for h in cfg["hosts"]}
        plan = self.plan(count=2, config=cfg, targets=targets)
        self.assertEqual([w["host"] for w in plan["workers"]], ["local", REMOTE])

    def test_board_and_outside_load_subtracted_at_all_levels(self):
        states = ("active", "blocked", "pending", "uncertain", "done", "failed")
        members = {s: dict(state=s, agent="codex", host="local") for s in states}
        cfg = dict(maxWorkers=8, perProvider=dict(codex=5, claude=5),
                   hosts={"local": dict(active={"claude": 1}, maxWorkers=7)})
        workers = self.plan(config=cfg, members=members)["workers"]
        self.assertEqual([w["agent"] for w in workers], ["claude", "codex"])
        cfg["hosts"]["local"]["maxWorkers"] = 10
        self.assertEqual(len(self.plan(config=cfg, members=members)["workers"]), 3)
        members["unknown"] = dict(state="???", agent="codex", host="local")
        with self.assertRaises(ValueError):
            self.plan(config=cfg, members=members)

    def test_local_first_reserves_flexible_provider_for_remote(self):
        cfg = dict(perProvider={"codex": 1, "claude": 1},
                   hosts={REMOTE: dict(providers=["claude"]), "local": dict(maxWorkers=1)})
        targets = {REMOTE: ("repo-remote", self.models), "local": ("repo-local", self.models)}
        result = self.plan(config=cfg, targets=targets)
        self.assertEqual([(w["host"], w["agent"], w["repoId"], w["quotaSource"])
                          for w in result["workers"]], [
                             ("local", "codex", "repo-local", "local"),
                             (REMOTE, "claude", "repo-remote", "local-shared")])
        self.assertEqual(self.plan(count=1, config=cfg, targets=targets)["workers"][0]["host"], "local")

    def test_shared_limit_is_unchanged_by_host_count(self):
        hosts = {"local": dict(maxWorkers=1), REMOTE: dict(providers=["codex"]),
                 "other-id": dict(providers=["codex"], active={"codex": 1})}
        targets = {h: ("repo", self.models) for h in hosts}
        result = self.plan(config=dict(hosts=hosts), targets=targets, busy=["claude"])
        self.assertEqual([w["host"] for w in result["workers"]], ["local", REMOTE])

    def test_configuration_rejects_mistakes(self):
        for config in (dict(version=2), dict(unknown=1), dict(maxWorkers=True), dict(perProvider={"x": 1}),
                       dict(marginPerWorker=0), dict(marginPerWorker=101), dict(hosts={}),
                       dict(hosts={" ": {}}), dict(hosts={REMOTE: {}}),
                       dict(hosts={REMOTE: dict(providers=["other"])}),
                       dict(hosts={"local": dict(active={"codex": -1})})):
            with self.subTest(config=config), self.assertRaises(ValueError):
                routes.settings(config)
        with self.assertRaises(ValueError):
            json.loads('{"version":1,"version":2}', object_pairs_hook=routes.unique_fields)


class Discovery(unittest.TestCase):
    def setUp(self):
        self.hosts = [dict(id=REMOTE, kind="environment", name="server"),
                      dict(id="ssh-id", kind="ssh", name="ssh")]
        self.setup = dict(hostId="local", projectId=PROJECT, kind="git", setupState="ready", repoId="remote-repo")
        self.setups = [self.setup]
        self.cfg = routes.settings(dict(hosts={REMOTE: dict(providers=["codex"])}))
        self.orca = Mock(side_effect=self.fake)
        self.patch = patch.object(routes, "orca", self.orca)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def fake(self, *args):
        if args == ("host", "list"):
            return dict(hosts=self.hosts)
        if args == ("project", "setups", "--project", PROJECT, "--environment", REMOTE):
            return dict(setups=self.setups)
        if args == ("agent", "installed", "--environment", REMOTE):
            return dict(agents=[dict(id="codex")])
        if args == ("agent", "models", "--agent", "codex", "--environment", REMOTE):
            return dict(agent="codex", models=[model("gpt-6.3-sol")])
        if args == ("account", "list"):
            return dict(rateLimits={"codex": usage("codex")}, accounts=["never-emit"])
        raise AssertionError(args)

    def test_only_exact_ids_and_declared_providers(self):
        for host in ("ssh-id", "server", "missing"):
            cfg = routes.settings(dict(hosts={host: dict(providers=["codex"])}))
            self.assertFalse(routes.discover(cfg, PROJECT, routes.PROVIDERS)[0])
        self.assertEqual(self.orca.call_count, 3)
        targets, skipped = routes.discover(self.cfg, PROJECT, routes.PROVIDERS)
        self.assertEqual(list(targets), [REMOTE])
        self.assertEqual(set(targets[REMOTE][1]), {"codex"})
        self.assertFalse(skipped)
        with self.assertRaises(ValueError):
            routes.discover(self.cfg, None, routes.PROVIDERS)
        self.hosts.append(self.hosts[0])
        self.assertFalse(routes.discover(self.cfg, PROJECT, routes.PROVIDERS)[0])

    def test_bad_ambiguous_or_unavailable_remote(self):
        for changes in (dict(hostId="ssh:1"), dict(kind="folder"), dict(setupState="pending"),
                        dict(projectId="wrong"), dict(repoId="")):
            with patch.dict(self.setup, changes):
                self.assertFalse(routes.discover(self.cfg, PROJECT, routes.PROVIDERS)[0])
        self.setups.append(self.setup)
        self.assertFalse(routes.discover(self.cfg, PROJECT, routes.PROVIDERS)[0])
        self.orca.side_effect = ValueError("unavailable")
        self.assertFalse(routes.discover(self.cfg, PROJECT, routes.PROVIDERS)[0])

    def test_skip_missing_agent_or_unconfirmed_model(self):
        with self.assertRaises(ValueError):
            routes.discover(self.cfg, PROJECT, routes.PROVIDERS, "forbidden")
        for missing in ("installed", "models"):
            def unavailable(*args):
                if args[:2] == ("agent", missing):
                    return {"agents": []} if missing == "installed" else {"agent": "claude"}
                return self.fake(*args)
            self.orca.side_effect = unavailable
            targets = routes.discover(self.cfg, PROJECT, routes.PROVIDERS)[0]
            self.assertEqual(targets[REMOTE][1], {})

    def test_local_default_cannot_inherit_unrelated_parent(self):
        self.orca.side_effect = None
        self.orca.return_value = dict(worktree=dict(hostId="local", repoId="parent", path=str(SKILL.parent)))
        with patch.object(routes.subprocess, "check_output", return_value=str(SKILL)):
            self.assertIsNone(routes.current_repo())
        self.orca.assert_called_once_with("worktree", "current", "--environment", "local")

    def test_command_loads_board_and_emits_only_plan(self):
        board = Mock()
        board.snapshot.return_value = {"members": {"a": dict(state="active", agent="codex", host=REMOTE)}}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "config.json"
            file.write_text(json.dumps(self.cfg))
            argv = ["routes.py", "code", "--coordinator", "codex", "--project", PROJECT, "--config",
                    str(file), "--board", tmp, "--tasks", "a1", "b2", "c3", "d4"]
            output = io.StringIO()
            with patch.object(sys, "argv", argv), patch.dict(sys.modules, board=board), \
                    patch.object(routes.time, "time", return_value=NOW), contextlib.redirect_stdout(output):
                self.assertEqual(routes.main(), 0)
            board.snapshot.assert_called_once_with(Path(tmp))
            plan = json.loads(output.getvalue())
            self.assertEqual([w["task"] for w in plan["workers"]], ["a1", "b2"])
            self.assertEqual(plan["deferredTasks"], ["c3", "d4"])
            self.assertNotIn("never-emit", output.getvalue())


if __name__ == "__main__":
    unittest.main()
