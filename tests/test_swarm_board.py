from contextlib import nullcontext
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D))
import board
import launch
import usage
sys.path.pop(0)


class Team(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "team"
        self.run = "run_12345678"
        self.worker = dict(agent="codex", model="sol", effort="high", host="server", task="parse", repoId="git")
        self.ws = "git::/demo/swarm-12345678-parse"
        fields = {k: self.worker[k] for k in ("agent", "model", "effort")}
        self.receipt = dict(ok=True, result=dict(runId=self.run, serverRunId="run_other", taskId="task_r",
            dispatchId="ctx_r", state="ready", stage="input_accepted", effects=[dict(kind="worktree", id=self.ws)],
            launch=dict(requested=fields, effective=fields.copy())))
        for obj, func in ((board.monitor, "arm"), (board, "read_orca"), (board.subprocess, "run")):
            mock = patch.object(obj, func)
            setattr(self, func + "_mock", mock.start())
            self.addCleanup(mock.stop)
        self.read_orca_mock.return_value = dict(runId=self.run)
        board.init(self.root, self.run)
        with board.edit(self.root) as doc:
            doc["members"]["parse"] = dict(**fields, repo="git", host="server",
                                          updated=time.time(), waiting=[], state="pending")
        self.args = SimpleNamespace(specs=Path(tmp.name), existing=None, base="a"*40, branch="main")
        (self.args.specs / "parse.md").write_text("Parse the input.")
        self.folder = self.root / "job-parse"

    def recover(self):
        self.folder.mkdir()
        (self.folder / "receipt.json").write_text(json.dumps(self.receipt))
        board.reconcile(self.root, "parse")

    def test_apply_default_agent_remote_then_settle_without_runtime_settings(self):
        with board.edit(self.root) as doc:
            doc["members"].clear()
            doc.update(deferred=["earlier", "parse"], deferredAgents={"earlier": "codex", "parse": "old"})
        worker = dict(self.worker, agent="custom-cli", model=None, effort=None, ageSeconds=0)
        plan = dict(projectId="p", workers=[worker], checkedAt=time.time(),
                    assignments={"parse": "custom-cli", "side": "custom-cli"})
        self.run_mock.return_value = SimpleNamespace(returncode=0, stdout=json.dumps(plan))
        self.receipt["result"]["launch"] = dict(requested=dict(agent="custom-cli", model=None),
                                                 effective=dict(agent="custom-cli", model="resolved"))
        config = str(self.root / "agents.json")
        argv = ["launch", str(self.root), "code", "--coordinator", "custom-chair",
                "--tasks", "parse", "side", "--specs", str(self.args.specs), "--project", "p",
                "--base", self.args.base, "--config", config, "--agent", "custom-cli",
                "--assign", "parse=custom-cli", "--assign", "side=custom-cli", "--apply"]

        def fake_start(cmd, stdout, stderr):
            self.assertEqual(cmd[cmd.index("--agent") + 1], "custom-cli")
            self.assertIn("--on", cmd)
            self.assertNotIn("--model", cmd)
            self.assertNotIn("--effort", cmd)
            json.dump(self.receipt, stdout)
            return nullcontext(SimpleNamespace(returncode=0, wait=lambda timeout: 0))

        with patch.object(launch.subprocess, "Popen", side_effect=fake_start) as start, \
                patch.object(sys, "argv", argv), patch("sys.stdout"):
            launch.main()
        self.assertEqual(start.call_count, 1)
        route = self.run_mock.call_args.args[0]
        self.assertEqual([route[i+1] for i, flag in enumerate(route) if flag == "--assign"],
                         ["parse=custom-cli", "side=custom-cli"])
        self.assertEqual(route[route.index("--config") + 1], config)
        self.assertEqual(route[route.index("--coordinator") + 1], "custom-chair")
        self.assertEqual(route[route.index("--agent") + 1], "custom-cli")
        for file in (self.folder / "task.md", self.root / "board.md"):
            self.assertIn("agent custom-cli, model client default, effort client default", file.read_text())
            self.assertNotIn("None", file.read_text())
        doc = board.snapshot(self.root)
        self.assertEqual(doc["deferred"], ["earlier", "side"])
        self.assertEqual(doc["deferredAgents"], {"earlier": "codex", "side": "custom-cli"})
        m = doc["members"]["parse"]
        self.assertEqual((m["launchAgent"], m["model"], m["effort"]), ("custom-cli", None, None))
        record = dict(taskId="task_r", dispatchId="ctx_r", state="succeeded", workspace=self.ws)
        home, remote = dict(record, runId=self.run), dict(record, runId="run_other")
        for a, b in ((dict(home, agent="wrong"), remote), (home, dict(remote, workspace="wrong")),
                     (home, dict(remote, settings={"runtime": {"agent": "wrong"}}))):
            self.read_orca_mock.side_effect = [a, b]
            with self.assertRaises(ValueError):
                board.state(self.root, "parse", "done", "oops", dispatch="ctx_r")
        self.read_orca_mock.side_effect = [home, remote]
        board.state(self.root, "parse", "done", "report received", dispatch="ctx_r")
        self.assertEqual(board.measure(self.root)["status"], "unknown")
        m = board.snapshot(self.root)["members"]["parse"]
        self.assertEqual(m["state"], "done")
        self.assertNotIn("providerEvidence", m)

    def test_optional_flags_and_explicit_launch_constraints(self):
        doc = board.snapshot(self.root)
        doc["members"].clear()
        for key, value in (("model", "specific-model"), ("effort", "high")):
            optional = "effort" if key == "model" else "model"
            wanted = {"agent": "other-cli", key: value}
            worker = dict(self.worker, host="local", **wanted, **{optional: None})
            _, _, cmd = launch.prepare(self.root, dict(workers=[worker], projectId="p"), worker, doc, self.args)
            self.assertEqual(cmd[cmd.index("--" + key) + 1], value)
            self.assertNotIn("--" + optional, cmd)
            settings = dict(requested=wanted, effective=dict(wanted, **{optional: None}))
            self.receipt["result"]["launch"] = settings
            self.assertEqual(launch.identify(self.receipt, self.run, worker, None)["state"], "active")
            for stage in ("requested", "effective"):
                for bad in ({"agent": "other-cli"}, {key: value}, dict(wanted, agent="replacement"),
                            dict(wanted, **{key: "replacement"})):
                    with patch.dict(settings, {stage: bad}), self.assertRaises(ValueError):
                        launch.identify(self.receipt, self.run, worker, None)
            with patch.dict(wanted, {optional: "unplanned"}), self.assertRaises(ValueError):
                launch.identify(self.receipt, self.run, worker, None)

    def test_explicit_setting_requires_runtime_evidence(self):
        fields = dict(agent="custom-cli", model="specific-model", effort=None)
        self.receipt["result"]["launch"] = dict(requested=fields, effective=fields)
        with board.edit(self.root) as doc:
            doc["members"]["parse"].update(**fields, host="local")
        self.recover()
        record = dict(runId=self.run, taskId="task_r", dispatchId="ctx_r", state="succeeded", workspace=self.ws)
        for runtime in ({}, {"model": "fallback"}, {"agent": "wrong", "model": "specific-model"}):
            self.read_orca_mock.return_value = dict(record, settings=dict(runtime=runtime))
            with self.assertRaises(ValueError):
                board.state(self.root, "parse", "done", "oops", dispatch="ctx_r")
        self.read_orca_mock.return_value = dict(record, settings=dict(runtime=dict(model="specific-model")))
        board.state(self.root, "parse", "done", "verified", dispatch="ctx_r")

    def test_default_settings_require_verified_launch_identity(self):
        self.recover()
        with board.edit(self.root) as doc:
            member = doc["members"]["parse"]
            member.update(model=None, effort=None)
            member.pop("launchAgent")
        with self.assertRaisesRegex(ValueError, "unverified launch agent"):
            board.state(self.root, "parse", "done", "no evidence", dispatch="ctx_r")

    def test_existing_and_unexpected_workspaces(self):
        doc = board.snapshot(self.root)
        with self.assertRaises(ValueError):
            launch.prepare(self.root, {}, dict(self.worker, task="PARSE"), doc, self.args)
        for k, v in (("repoId", "other"), ("model", "other"), ("task", "other")):
            with self.assertRaises(ValueError):
                launch.identify(self.receipt, self.run, dict(self.worker, **{k: v}), None)
        with self.assertRaises(ValueError):
            launch.identify(self.receipt, self.run, self.worker, "git::/other")
        self.receipt["result"].pop("serverRunId")
        with self.assertRaises(ValueError):
            launch.identify(self.receipt, self.run, self.worker, None)

    def test_remote_start_blocked_and_reconciliation(self):
        self.receipt["result"].update(state="starting", stage="awaiting_agent")
        self.recover()
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["state"], "blocked")
        with self.assertRaises(ValueError):
            board.reconcile(self.root, "parse")
        self.assertFalse(self.run_mock.called)
        self.assertEqual(board.monitor_snapshot(self.root)["tasks"][0]["stopReason"], "start-blocked")

    def test_settlement_checks_both_run_ids_and_runtime(self):
        self.recover()
        r = dict(taskId="task_r", dispatchId="ctx_r", state="succeeded", workspace=self.ws)
        local, remote = dict(r, runId=self.run), dict(r, runId="run_other")
        for a, b in ((local, remote), (local, local), (dict(local, state="failed"), remote)):
            self.read_orca_mock.side_effect = [a, b]
            with self.assertRaises(ValueError):
                board.state(self.root, "parse", "done", "oops", dispatch="ctx_r")
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["state"], "active")
        remote.update(settings={"runtime": dict(model="sol", effort="high")})
        self.read_orca_mock.side_effect = [local, remote]
        board.state(self.root, "parse", "done", "verified", dispatch="ctx_r")
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["state"], "done")
        with self.assertRaises(ValueError):
            board.state(self.root, "parse", "active", "late", dispatch="ctx_r")

    def test_local_broadcast_receipt(self):
        # Captured local Orca @all response, with both message IDs anonymised.
        reply = dict(ok=True, result=dict(messageIds=["msg_one", "msg_two"], recipients=2))
        self.recover()
        with board.edit(self.root) as doc:
            doc["members"]["parse"]["host"] = "local"
            doc["members"]["other"] = dict(doc["members"]["parse"], dispatch="ctx_l")
        roster = dict(workers=[dict(dispatchId=d, outcome="in_progress") for d in ("ctx_r", "ctx_l")])
        self.read_orca_mock.side_effect = [dict(runId=self.run), roster] * 2

        def fake_send(cmd, stdout, **kwargs):
            self.assertEqual(cmd[cmd.index("--to") + 1], "@all")
            json.dump(reply, stdout)
            return SimpleNamespace(returncode=0)

        self.run_mock.side_effect = fake_send
        board.post(self.root, "chair", "shared", "@all", "v1")
        self.assertEqual(board.snapshot(self.root)["events"][-1]["kind"], "accepted")
        reply["result"]["recipients"] = 1
        with self.assertRaises(ValueError):
            board.post(self.root, "chair", "second", "@all", "v2")
        self.assertEqual(board.snapshot(self.root)["events"][-1]["kind"], "unconfirmed")

    def test_mixed_team_relay_and_repeat_protection(self):
        self.recover()
        with board.edit(self.root) as doc:
            doc["members"]["local"] = dict(doc["members"]["parse"], dispatch="ctx_l", host="local")
        self.read_orca_mock.side_effect = [dict(runId=self.run), dict(workers=[
            dict(dispatchId="ctx_r", state="ready"), dict(dispatchId="ctx_l", outcome="in_progress")])]
        with patch.object(board, "send") as send:
            board.post(self.root, "chair", "shared", "@all", "v1")
            self.assertEqual([x.args[3] for x in send.call_args_list], ["dispatch:ctx_l", "dispatch:ctx_r"])
            with self.assertRaises(ValueError):
                board.post(self.root, "chair", "repeat", "local", "v1")
            self.assertEqual(send.call_count, 2)

    def test_broadcast_refuses_incomplete_or_unsafe_roster(self):
        self.recover()
        for reason in (None, "lost", "start-blocked", "exited", "finished"):
            with board.edit(self.root) as doc:
                doc["members"]["parse"].update(state="blocked", stopReason=reason)
            roster = dict(workers=[dict(dispatchId="ctx_r", state="ready")], truncated=reason is None)
            self.read_orca_mock.side_effect = [dict(runId=self.run), roster]
            with patch.object(board, "send") as send, self.assertRaises(ValueError):
                board.post(self.root, "chair", "shared", "@all", "msg")
            send.assert_not_called()

    def test_private_ack_excluded_from_shared_context(self):
        with patch.object(board, "send") as send:
            board.post(self.root, "chair", "private", key="answer", reply="msg_123")
            self.assertEqual(send.call_args.args[3:5], ("msg_123", "reply"))
        doc = board.snapshot(self.root)
        self.assertNotIn("private", board.render(doc, shared=True))
        self.assertIn("private", board.render(doc))
        doc["members"].clear()
        prepared = launch.prepare(self.root, dict(workers=[self.worker], projectId="p"), self.worker, doc, self.args)
        self.assertNotIn("private", prepared[1])
        self.assertIn("--on", prepared[2])
        self.assertNotIn("--environment", prepared[2])

    def test_legacy_delivery_requires_ready_dispatch_in_own_run(self):
        self.run_mock.return_value = SimpleNamespace(returncode=0, stdout="--to --delivery")
        self.assertEqual(board.delivery(self.run, "ctx_r"), ["--delivery", "immediate"])
        self.run_mock.return_value = SimpleNamespace(returncode=0, stdout="--to")
        r = dict(runId=self.run, dispatchId="ctx_r", state="ready")
        self.read_orca_mock.return_value = r
        self.assertEqual(board.delivery(self.run, "ctx_r"), [])
        for item in (dict(r, runId="other"), dict(r, dispatchId="ctx_z"), dict(r, state="succeeded")):
            self.read_orca_mock.return_value = item
            with self.assertRaises(ValueError):
                board.delivery(self.run, "ctx_r")

    @patch.object(board, "delivery", return_value=["--delivery", "immediate"])
    def test_unknown_delivery_is_not_replayed(self, _delivery):
        self.recover()
        self.run_mock.return_value.returncode = 1
        for _ in range(2):
            with self.assertRaises(ValueError):
                board.post(self.root, "chair", "decision", "parse", "one")
        self.assertEqual(self.run_mock.call_count, 1)
        self.assertIn("unconfirmed", (self.root / "board.md").read_text())

    def test_remote_counters_filter_and_identity(self):
        self.recover()
        board.measure(self.root)
        row = json.loads((self.root / "parse.request.json").read_text())
        self.assertEqual(row["runId"], "run_other")
        counts = dict(inputTokens=10, outputTokens=3, totalTokens=13)
        response = dict(usage.result(dict(row, complete=True, verifiedEffort="high"), counts), private="never import")
        report = self.root / "report.json"
        report.write_text(json.dumps(dict(dispatches=dict(ctx_r=response))))
        self.assertEqual(board.measure(self.root, [report])["totalTokens"], 13)
        self.assertNotIn("never import", (self.root / "usage.json").read_text())
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["providerEvidence"],
                         {"model": "sol", "effort": "high"})
        board.measure(self.root)
        self.assertNotIn("providerEvidence", board.snapshot(self.root)["members"]["parse"])
        with self.assertRaises(ValueError):
            board.measure(self.root, [report, report])
        response.update(runId=self.run)
        report.write_text(json.dumps(dict(dispatches=dict(ctx_r=response))))
        with self.assertRaises(ValueError):
            board.measure(self.root, [report])

    def test_repeated_block_and_worker_heartbeat(self):
        self.recover()
        def incident():
            return board.monitor.diagnose(board.monitor_snapshot(self.root))["alerts"][0]["key"]
        board.state(self.root, "parse", "blocked", "a", dispatch="ctx_r")
        first = incident()
        board.state(self.root, "parse", "blocked", "still a", dispatch="ctx_r")
        self.assertEqual(first, incident())
        board.state(self.root, "parse", "active", "progress", dispatch="ctx_r")
        with patch.object(time, "time", return_value=200):
            board.post(self.root, "parse", "note", dispatch="ctx_r")
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["updated"], 200)
        board.state(self.root, "parse", "blocked", "again", dispatch="ctx_r")
        self.assertNotEqual(first, incident())

    def test_known_local_failure_releases_capacity(self):
        with patch.object(launch.subprocess, "Popen", side_effect=OSError()), patch("sys.stderr"):
            result = launch.start(self.root, self.run, self.worker, None, (self.folder, "spec", ["fake"]))
        self.assertEqual(result["state"], "failed")
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["state"], "failed")

    def test_recover_remote_request(self):
        self.folder.mkdir()
        original = dict(self.receipt["result"], runId="run_other")
        original.pop("serverRunId")
        record = dict(requestId="request", state="completed", method="orchestration.workerStart", receipt=original)
        self.read_orca_mock.side_effect = [dict(record, state="absent"), record, self.receipt["result"]]
        with self.assertRaises(ValueError):
            board.reconcile(self.root, "parse", "request")
        board.reconcile(self.root, "parse", "request")
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["executionRun"], "run_other")
        self.assertFalse(self.run_mock.called)

    def test_closed_task_repair_runs_under_fresh_reservation(self):
        self.recover()
        self.args.existing = self.ws
        worker = dict(self.worker, task="fix")
        (self.args.specs / "fix.md").write_text("repair")
        plan = dict(workers=[worker], projectId="p")
        with self.assertRaises(ValueError):
            launch.prepare(self.root, plan, worker, board.snapshot(self.root), self.args)
        with board.edit(self.root) as doc:
            doc["members"]["parse"]["state"] = "done"
        request = launch.prepare(self.root, plan, worker, board.snapshot(self.root), self.args)
        self.assertIn("id:" + self.ws, request[2])

    def test_zero_capacity_records_remaining_tasks_and_ceiling(self):
        self.args.__dict__.update(directory=self.root, role="code", coordinator="codex", count=2,
                                  tasks=["later"], project="p", config=None, host=None, agent=None,
                                  deadline_seconds=None, claude_isolated=False, apply=True)
        self.run_mock.return_value = SimpleNamespace(returncode=2, stdout='{"workers": []}')
        with self.assertRaises(ValueError), patch("sys.stdout"):
            launch.launch(self.args)
        snap = board.snapshot(self.root)
        self.assertEqual((snap["deferred"], snap["ceiling"]), (["later"], 2))
        with self.assertRaises(ValueError), patch.object(sys, "argv", ["board", str(self.root), "close"]):
            board.main()

    def test_zero_capacity_pin_changes_and_withdrawal(self):
        self.args.__dict__.update(directory=self.root, role="code", coordinator="codex", count=2,
                                  tasks=["later", "free"], project="p", config=None, host=None, agent=None,
                                  deadline_seconds=None, claude_isolated=False, apply=True)
        for agent in ("old", "new"):
            self.args.assign = ["later=" + agent]
            plan = dict(workers=[], assignments={"later": agent})
            self.run_mock.return_value = SimpleNamespace(returncode=2, stdout=json.dumps(plan))
            with self.assertRaises(ValueError), patch("sys.stdout"):
                launch.launch(self.args)
            doc = board.snapshot(self.root)
            self.assertEqual(doc["deferredAgents"], {"later": agent})
            self.assertIn(f"later ({agent})", board.render(doc))
        with patch.object(sys, "argv", ["board", str(self.root), "withdraw", "later", "--note", "superseded"]):
            board.main()
        doc = board.snapshot(self.root)
        self.assertEqual(doc["deferred"], ["free"])
        self.assertEqual(doc["deferredAgents"], {})

    def test_settled_worker_is_not_reported_as_silent(self):
        self.recover()
        with board.edit(self.root) as doc:
            doc["members"]["parse"]["updated"] = 0
        alert, = board.monitor.diagnose(board.monitor_snapshot(self.root))["alerts"]
        with patch.object(board, "evidence", return_value={"state":"succeeded"}), patch.object(board, "send"):
            self.assertTrue(board.monitor_alert(self.root, **alert))
            self.assertFalse(board.monitor_alert(self.root, **alert))
        self.assertEqual(board.snapshot(self.root)["events"][-1]["kind"], "settlement")

    def test_bad_dispatch_and_invalid_wait(self):
        self.recover()
        with self.assertRaises(ValueError):
            board.state(self.root, "parse", "active", "bad", dispatch="wrong")
        with self.assertRaises(ValueError):
            board.state(self.root, "parse", "blocked", "bad", waiting=["parse"], dispatch="ctx_r")
        with self.assertRaises(ValueError):
            board.state(self.root, "parse", "active", "bad", reason="lost", dispatch="ctx_r")
        with self.assertRaises(ValueError):
            board.post(self.root, "parse", "bad", dispatch="wrong")

    def test_empty_recipient_never_becomes_public(self):
        for key in ("reply", "to"):
            with self.assertRaises(ValueError):
                board.post(self.root, "chair", "private", key="k", **{key: ""})
        self.assertNotIn("private", board.render(board.snapshot(self.root), shared=True))

    def test_blocked_update_cannot_clear_startup_guard(self):
        self.receipt["result"].update(state="starting", stage="awaiting_agent")
        self.recover()
        board.state(self.root, "parse", "blocked", "still waiting", dispatch="ctx_r")
        with patch.object(board, "evidence", return_value={"state":"starting"}):
            with self.assertRaises(ValueError):
                board.state(self.root, "parse", "active", "too soon", dispatch="ctx_r")
        with self.assertRaises(ValueError):
            board.post(self.root, "chair", "test", "parse", "k")

    def measured(self, effort):
        board.measure(self.root)
        request = json.loads((self.root / "parse.request.json").read_text())
        response = usage.result(dict(request, complete=True, verifiedEffort=effort),
                                dict(inputTokens=10, outputTokens=3, totalTokens=13))
        report = self.root / "report.json"
        report.write_text(json.dumps(dict(dispatches=dict(ctx_r=response))))
        board.measure(self.root, [report])
        return request

    def settle(self, runtime, status="done"):
        r = dict(taskId="task_r", dispatchId="ctx_r", state="succeeded", workspace=self.ws)
        self.read_orca_mock.side_effect = [dict(r, runId=self.run),
            dict(r, runId="run_other", settings={"runtime": runtime})]
        board.state(self.root, "parse", status, "check", dispatch="ctx_r")

    def test_conflicting_measured_effort_never_settles(self):
        self.recover()
        self.measured("low")
        with self.assertRaisesRegex(ValueError, "conflicting provider"):
            self.settle(dict(model="sol", effort="high"))
        self.settle({}, "unverified")

    def test_late_conflict_persists_after_unknown_measurement(self):
        self.recover()
        self.settle(dict(model="sol", effort="high"))
        self.measured("low")
        board.measure(self.root)
        member = board.snapshot(self.root)["members"]["parse"]
        self.assertEqual(member["state"], "unverified")
        self.assertEqual(member["providerConflict"]["effort"], "low")
        with self.assertRaisesRegex(ValueError, "conflicting provider"):
            self.settle(dict(model="sol", effort="high"))

    def test_provider_can_fill_gaps_but_never_override_runtime(self):
        self.recover()
        self.measured("high")
        with self.assertRaisesRegex(ValueError, "changed runtime"):
            self.settle(dict(model="sol", effort="low"))
        self.settle(dict(model="sol"))

    def test_wrong_provider_model_blocks_settlement_even_without_counts(self):
        self.recover()
        board.measure(self.root)
        request = json.loads((self.root / "parse.request.json").read_text())
        response = usage.result(dict(request, conflict="model"))
        report = self.root / "report.json"
        report.write_text(json.dumps(dict(dispatches=dict(ctx_r=response))))
        board.measure(self.root, [report])
        with self.assertRaisesRegex(ValueError, "conflicting provider"):
            self.settle(dict(model="sol", effort="high"))

    def test_follow_up_can_disqualify_an_already_settled_worker(self):
        self.recover()
        self.settle(dict(model="sol", effort="high"))
        board.measure(self.root)
        request = json.loads((self.root / "parse.request.json").read_text())
        response = usage.result(dict(request, rootDispatchId="ctx_r", taskId="task_child",
                                     dispatchId="ctx_child", conflict="model"))
        report = self.root / "report.json"
        report.write_text(json.dumps(dict(dispatches=dict(ctx_child=response))))
        board.measure(self.root, [report])
        member = board.snapshot(self.root)["members"]["parse"]
        self.assertEqual(member["state"], "unverified")
        self.assertEqual(member["providerConflict"], {"field": "model"})

    def test_measured_model_only_without_effort(self):
        with board.edit(self.root) as doc:
            doc["members"]["parse"]["effort"] = None
        self.receipt["result"]["launch"]["requested"]["effort"] = None
        self.recover()
        self.measured(None)
        self.settle({})

    def test_effective_default_for_usage_only(self):
        with board.edit(self.root) as doc:
            doc["members"]["parse"].update(model=None, effort=None)
        self.receipt["result"]["launch"]["requested"] = {"agent": "codex"}
        self.recover()
        self.assertEqual(self.measured("high")["model"], "sol")
        member = board.snapshot(self.root)["members"]["parse"]
        self.assertIsNone(member["model"])
        self.assertNotIn("providerEvidence", member)
        self.settle({})

    def test_fable_client_default_is_not_an_ordinary_review(self):
        worker = dict(self.worker, model=None, effort=None, agent="claude")
        self.receipt["result"]["launch"] = dict(requested={"agent": "claude"},
            effective={"agent": "claude", "model": "claude-fable-5-2"})
        tracked = launch.identify(self.receipt, self.run, worker, None)
        self.assertEqual(tracked["state"], "blocked")
        self.assertEqual(tracked["dispatch"], "ctx_r")
        self.assertTrue(tracked["extraSettings"])
        with self.assertRaisesRegex(ValueError, "unexpected Fable"):
            launch.verify.receipt({"workers": [worker]}, self.receipt, self.run, self.ws, "claude")

    def test_launch_extension_keeps_identity_but_not_approval(self):
        self.receipt["result"]["launch"]["effective"]["newSetting"] = "opaque"
        self.recover()
        with self.assertRaisesRegex(ValueError, "unrecognised launch settings"):
            self.settle(dict(model="sol", effort="high"))
        self.settle({}, "unverified")

    def test_truncated_receipt_requires_extra_proof_and_no_dispatch_hint(self):
        self.folder.mkdir()
        receipt = self.folder / "receipt.json"
        for raw, incomplete in [('{"ok":', False), ('{"ok":true,', True), ('{"dispatchId":', True),
                                ('{"ok":true}', True)]:
            receipt.write_text(raw)
            self.read_orca_mock.side_effect = [dict(runId=self.run), dict(workers=[])]
            with self.assertRaises(ValueError):
                board.resolve_absent(self.root, "parse", "Confirmed by a separate operator", incomplete)
        receipt.write_text('{"ok":')
        self.read_orca_mock.side_effect = [dict(runId=self.run), dict(workers=[])]
        board.resolve_absent(self.root, "parse", "Confirmed CLI exit before sending", True)
        self.assertEqual(receipt.read_text(), '{"ok":')
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["state"], "failed")

    def test_stale_queued_launch_never_calls_cli(self):
        worker = dict(self.worker, ageSeconds=895, checkedAt=time.time()-10, quotaSource="local")
        with patch.object(launch.subprocess, "Popen") as start, patch("sys.stderr"):
            result = launch.start(self.root, self.run, worker, None, (self.folder, "spec", ["fake"]))
        self.assertFalse(start.called)
        self.assertEqual(result["state"], "failed")

    def test_monitor_loses_race_with_close_without_writing_or_sending(self):
        before = board.snapshot(self.root)
        with board.edit(self.root) as doc:
            doc["closed"] = True
        closed = board.snapshot(self.root)
        with patch.object(board, "snapshot", side_effect=[before, closed]):
            sent = board.monitor_alert(self.root, "key", "blocked", ["parse"], "old")
        self.assertFalse(sent)
        self.assertFalse(self.run_mock.called)
        self.assertEqual(board.snapshot(self.root), closed)
        with self.assertRaisesRegex(ValueError, "board closed"), board.edit(self.root):
            self.fail("closed boards are read-only")

    def test_confirmed_absence_rejects_stray_dispatch(self):
        self.read_orca_mock.side_effect = [dict(runId=self.run), dict(workers=[dict(dispatchId="unknown")]),
                                           dict(runId=self.run), dict(workers=[])]
        with self.assertRaises(ValueError):
            board.resolve_absent(self.root, "parse", "Local reservation interrupted before start")
        board.resolve_absent(self.root, "parse", "Local reservation interrupted before start")
        self.assertEqual(board.snapshot(self.root)["members"]["parse"]["state"], "failed")
