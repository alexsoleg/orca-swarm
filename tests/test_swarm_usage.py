import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL))
import usage
sys.path.pop(0)


class Usage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.worktree = "repo::/tmp/swarm-test"
        self.orca = sqlite3.connect(self.root / "orchestration.db")
        self.journal = sqlite3.connect(self.root / "agent-session-domain.db")
        self.addCleanup(self.orca.close)
        self.addCleanup(self.journal.close)
        self.orca.executescript("""
            CREATE TABLE dispatch_contexts(id, run_id, task_id, assignee_orca_session_id,
                follow_up_of_dispatch_id, dispatched_at, completed_at);
            CREATE TABLE worker_dispatches(dispatch_id, worktree_id);
            CREATE TABLE remote_dispatch_attachments(dispatch_id, home_run_id, task_id,
                worktree_id, effects);
        """)
        self.journal.executescript("""
            CREATE TABLE agent_session_records(session_id, record_json);
            CREATE TABLE journal_submission_attempts(session_id, current, dispatch_state,
                submitted_at, payload_json);
            CREATE TABLE journal_items(session_id, kind, root, hidden, provider_turn_id,
                turn_completed_at);
        """)
        self.claude = self.worker("claude", "c", 2)
        self.codex = self.worker("codex", "x", 1)

    def worker(self, agent, key, size):
        session, native, model = "session-" + key, "native-" + key, agent + "-test"
        handle = {"provider": agent, "sessionId" if agent == "claude" else "threadId": native}
        record = dict(provider=agent, accountHome=dict(path=str(self.root)),
                      location=dict(workspaceId=self.worktree, executionHostId="local"),
                      providerHandleChain=[dict(origin="created", handle=handle)],
                      lastTurn=dict(prompt="PRIVATE", reply="PRIVATE"))
        self.journal.execute("INSERT INTO agent_session_records VALUES (?,?)",
                             (session, json.dumps(record)))
        rows = []
        if agent == "codex":
            path = self.root / "sessions/1970/01/01/rollout-test-native-x.jsonl"
            rows.append(dict(type="session_meta", payload=dict(id=native, cwd="/tmp/swarm-test")))
        else:
            path = self.root / "projects/-tmp-swarm-test/native-c.jsonl"
        for i in range(size):
            dispatch, task, turn = key + str(i), "task-" + key + str(i), "turn-" + key + str(i)
            self.orca.execute("INSERT INTO dispatch_contexts VALUES (?,?,?,?,?,?,?)",
                              (dispatch, "run", task, session, key + str(i-1) if i else None,
                               f"1970-01-01 00:00:{i}0", f"1970-01-01T00:00:{i}8.000Z"))
            self.orca.execute("INSERT INTO worker_dispatches VALUES (?,?)", (dispatch, self.worktree))
            submitted = dict(providerItemId=f"{agent}:{native}:{turn}", options=dict(model=model), origin="host",
                             source=dict(kind="agent"))
            self.journal.execute("INSERT INTO journal_submission_attempts VALUES (?,1,'accepted',?,?)",
                                 (session, i * 10000 + 100, json.dumps(submitted)))
            self.journal.execute("INSERT INTO journal_items VALUES (?,'turn',1,0,?,?)",
                                 (session, turn, i * 10000 + 8100))
            if agent == "claude":
                owner = dict(sessionId=native, cwd="/tmp/swarm-test")
                counts = dict(input_tokens=2, cache_creation_input_tokens=11, cache_read_input_tokens=70,
                              output_tokens=7+i, output_tokens_details=dict(thinking_tokens=1))
                message = dict(id="msg-" + turn, model=model, usage=counts, content="PRIVATE")
                block = dict(owner, type="assistant", message=message)
                rows.extend([dict(owner, type="user", uuid=turn, turnPromptId="p"), block,
                             dict(owner, type="user", uuid="tool"), block,
                             dict(type="cost-state", totalCostUSD=12345678, modelUsage={})])
            else:
                context = dict(cwd="/tmp/swarm-test", model=model, turn_id=turn, effort="high")
                rows.append(dict(type="turn_context", payload=context))
                for n in (33, 50):
                    counts = dict(input_tokens=n, cached_input_tokens=31, output_tokens=6,
                                  reasoning_output_tokens=3, total_tokens=n+6)
                    record = dict(thread_id=native, turn_id=turn, turn_token_usage=counts,
                                  thread_token_usage=dict(total_tokens=99999))
                    rows.append(dict(type="token_usage_record", payload=record))
        path.parent.mkdir(parents=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        self.orca.commit()
        self.journal.commit()
        effects = [dict(kind="worktree", id=self.worktree),
                   dict(kind="terminal", action="created", role="agent", sessionId=session)]
        return dict(ok=True, result=dict(dispatchId=key+"0", taskId="task-"+key+"0",
                    runId="run", effects=effects, launch=dict(effective=dict(agent=agent, model=model)),
                    objective="PRIVATE"))

    def report(self, *rows, follow_ups=False):
        return usage.report(rows, orca_dir=self.root, follow_ups=follow_ups)

    def test_unmetered_receipt_request_and_import(self):
        # A matching dispatch and workspace cannot assign its usage to another agent.
        launch = self.codex["result"]["launch"]
        for agent, selector in (("future-cli_2.1", None), ("other", "provider/family:next"),
                                ("codex", None), ("claude", None)):
            with self.subTest(agent=agent, model=selector):
                launch["effective"] = dict(agent=agent, model=selector, effort=None)
                request = usage.receipt(self.codex)
                self.assertEqual(request["model"], selector)
                with patch.object(usage, "database", side_effect=AssertionError("unexpected data access")):
                    row = self.report(self.codex, request)["dispatches"]["x0"]
                remote = usage.remote_row("x0", row)
                for item in (row, remote, usage.result(request)):
                    self.assertEqual(item["agent"], agent)
                    self.assertEqual(item["model"], selector)
                    self.assertEqual(item["status"], "unknown")
                    self.assertTrue(all(item[k] is None for k in usage.FIELDS))
                    self.assertIsNone(item["source"])
                    self.assertNotIn("verifiedEffort", item)
                for forged in (dict(totalTokens=0), dict(verifiedEffort="high"),
                               dict(source="codex.turn_token_usage")):
                    with self.assertRaises(ValueError):
                        usage.remote_row("x0", dict(row, **forged))
                measured = self.report(self.claude)["dispatches"]["c0"]
                with self.assertRaises(ValueError):
                    usage.remote_row("c0", dict(measured, agent=agent, model=selector))
        launch["effective"] = dict(agent="custom")
        self.codex["result"]["model"] = "ignored-top-level-model"
        mixed = self.report(self.codex, self.claude)
        self.assertIsNone(mixed["dispatches"]["x0"]["model"])
        self.assertEqual(mixed["total"]["status"], "partial")
        self.assertEqual(mixed["total"]["totalTokens"], 90)
        self.assertIsNone(mixed["providers"]["custom"]["totalTokens"])

    def test_selector_validation(self):
        row = usage.receipt(self.codex)
        for key, invalid in (("agent", "-flag"), ("agent", "a/b"), ("agent", "x"*129),
                             ("model", "-flag"), ("model", "two words"), ("model", ""),
                             ("model", "a\x00b"), ("model", "x"*257), ("model", 12)):
            with self.assertRaises(ValueError):
                usage.receipt(dict(row, **{key: invalid}))

    def test_followups_and_duplicate_blocks(self):
        initial = self.report(self.claude, self.claude, self.codex)
        self.assertEqual(initial["total"]["totalTokens"], 146)
        follow = dict(usage.receipt(self.claude), dispatchId="c1", taskId="task-c1")
        self.assertEqual(self.report(follow)["total"]["totalTokens"], 91)
        self.assertEqual(self.report(follow, follow_ups=True)["total"]["totalTokens"], 91)
        minimal = dict(usage.receipt(self.claude), sessionId=None)
        self.assertEqual(self.report(minimal, self.claude)["total"]["totalTokens"], 90)
        full = self.report(self.claude, follow, self.codex, follow_ups=True)
        self.assertEqual(full["total"]["totalTokens"], 237)
        self.assertEqual(full["total"]["status"], "measured")
        self.assertEqual(full["agents"]["c0"]["dispatchCount"], 2)
        self.assertEqual(full["tasks"]["task-c1"]["totalTokens"], 91)
        self.assertEqual(full["providers"]["claude"]["totalTokens"], 181)
        self.assertEqual(full["providers"]["codex"]["inputTokens"], 50)
        self.assertEqual(full["total"]["reasoningTokens"], 5)
        self.assertEqual(full["total"]["cachedInputTokens"], 171)
        self.assertIsNone(full["total"]["cacheWriteTokens"])
        self.assertEqual(full["dispatches"]["c1"]["cacheWriteTokens"], 11)
        for private in ("PRIVATE", "12345678", "native-c", "session-c", str(self.root), self.worktree):
            self.assertNotIn(private, json.dumps(full))

    def test_missing_and_partial_are_not_zero(self):
        empty = self.root / "unavailable"
        result = usage.report([self.claude], orca_dir=empty)
        self.assertFalse(empty.exists())
        self.assertIsNone(result["total"]["totalTokens"])
        self.assertEqual(result["total"]["status"], "unknown")
        path, = self.root.glob("projects/*/*.jsonl")
        path.write_text("invalid PRIVATE\n")
        partial = self.report(self.claude, self.codex, follow_ups=True)
        self.assertEqual(partial["total"]["status"], "partial")
        self.assertEqual(partial["total"]["totalTokens"], 56)
        self.assertEqual(partial["total"]["observedCount"], 1)
        self.assertEqual(partial["total"]["dispatchCount"], 3)
        self.assertIsNone(partial["providers"]["claude"]["totalTokens"])
        self.assertNotIn("PRIVATE", json.dumps(partial))

    def test_unsettled_turn(self):
        self.journal.execute("UPDATE journal_items SET turn_completed_at=NULL")
        self.journal.commit()
        ongoing = self.report(self.codex)
        self.assertEqual(ongoing["total"]["status"], "partial")
        self.assertEqual(ongoing["total"]["totalTokens"], 56)

    def test_group_messages_and_steering(self):
        # Claude: a group message opened a second turn in the same dispatch.
        self.orca.execute("DELETE FROM dispatch_contexts WHERE id='c1'")
        self.orca.execute("UPDATE dispatch_contexts SET completed_at='1970-01-01 00:00:18' WHERE id='c0'")
        self.orca.commit()
        # Codex: two admissions addressed the same turn (steering).
        self.journal.execute("""INSERT INTO journal_submission_attempts
            SELECT session_id,current,dispatch_state,submitted_at+1,payload_json
            FROM journal_submission_attempts WHERE session_id='session-x'""")
        self.journal.commit()
        report = self.report(self.claude, self.codex)
        self.assertEqual(report["dispatches"]["c0"]["totalTokens"], 181)
        self.assertEqual(report["dispatches"]["x0"]["totalTokens"], 56)
        self.journal.execute("""UPDATE journal_submission_attempts
            SET payload_json=json_set(payload_json,'$.source.kind','user') WHERE submitted_at=101""")
        self.journal.commit()
        self.assertEqual(self.report(self.codex)["total"]["status"], "unknown")

    def test_wrong_identity_or_ambiguous_window(self):
        projected = usage.receipt(self.claude)
        for field in ("runId", "sessionId", "model", "worktreeId", "taskId", "agent"):
            altered = dict(projected, **{field: "different"})
            self.assertEqual(self.report(altered)["total"]["status"], "unknown", field)
        self.orca.execute("UPDATE dispatch_contexts SET completed_at=NULL")
        self.orca.commit()
        self.assertEqual(self.report(self.claude)["total"]["status"], "unknown")

    def test_remote_requires_dedicated_turn(self):
        for raw in (self.claude, self.codex):
            row = usage.receipt(raw)
            self.orca.execute("INSERT INTO remote_dispatch_attachments VALUES (?,?,?,?,?)",
                              (row["dispatchId"], row["runId"], row["taskId"], self.worktree,
                               json.dumps(raw["result"]["effects"])))
        self.orca.execute("DELETE FROM dispatch_contexts")
        self.orca.commit()
        self.assertEqual(self.report(self.claude)["total"]["status"], "unknown")
        self.assertEqual(self.report(self.codex)["total"]["totalTokens"], 56)
        self.codex["result"]["serverRunId"] = "run_execution"
        result = self.report(self.codex)
        self.assertEqual(result["total"]["totalTokens"], 56)
        self.assertEqual(result["dispatches"]["x0"]["runId"], "run_execution")

    def test_execution_run_and_unlinked_terminal(self):
        self.claude["result"].update(runId="coordinator", serverRunId="run")
        self.assertEqual(self.report(self.claude)["dispatches"]["c0"]["runId"], "run")
        self.orca.execute("UPDATE dispatch_contexts SET assignee_orca_session_id=NULL WHERE id='c0'")
        self.orca.commit()
        del self.claude["result"]["effects"][1]["sessionId"]
        row = self.report(self.claude)["dispatches"]["c0"]
        self.assertEqual(row["status"], "unknown")
        self.assertIsNone(row["totalTokens"])

    def test_codex_terminal_requires_exclusive_runtime_link(self):
        path, = self.root.glob("sessions/*/*/*/*.jsonl")
        records = path.read_text().splitlines()
        def event(kind):
            return json.dumps(dict(type="event_msg", timestamp="1970-01-01T00:00:02.000Z",
                                   payload=dict(type=kind, turn_id="turn-x0",
                                                turn_attribution=dict(root_turn_id="turn-x0"))))
        records.insert(1, event("task_started"))
        records.append(event("task_complete"))
        path.write_text("\n".join(records) + "\n")
        self.orca.executescript("""
            ALTER TABLE dispatch_contexts ADD COLUMN assignee_handle;
            ALTER TABLE dispatch_contexts ADD COLUMN status;
            ALTER TABLE worker_dispatches ADD COLUMN agent_terminal_handle;
            ALTER TABLE worker_dispatches ADD COLUMN start_options;
            ALTER TABLE worker_dispatches ADD COLUMN effects;
            CREATE TABLE worker_terminal_resources(owner_dispatch_id,origin_dispatch_id,
                worktree_id,terminal_handle,prior_owner_dispatch_ids,resume_session);
            UPDATE dispatch_contexts SET assignee_orca_session_id=NULL,assignee_handle='terminal',
                status='completed' WHERE id='x0';
        """)
        raw = self.codex["result"]
        del raw["effects"][1]["sessionId"]
        raw["launch"]["effective"]["effort"] = "high"
        self.orca.execute("""UPDATE worker_dispatches SET agent_terminal_handle='terminal',
            start_options=?, effects=? WHERE dispatch_id='x0'""",
                          (json.dumps(dict(launch=raw["launch"])), json.dumps(raw["effects"])))
        link = dict(id="native-x", transcriptPath=str(path), cwd="/tmp/swarm-test")
        self.orca.execute("""INSERT INTO worker_terminal_resources
            VALUES ('x0','x0',?,'terminal','[]',?)""",
                          (self.worktree, json.dumps(dict(agent="codex", providerSession=link))))
        self.orca.commit()
        with self.assertRaisesRegex(usage.Unknown, "unverified terminal provider session"):
            short = dict(link, transcriptPath=str(Path(path.anchor) / path.name))
            self.orca.execute("UPDATE worker_terminal_resources SET resume_session=?",
                              (json.dumps(dict(agent="codex", providerSession=short)),))
            usage.terminal_worker(self.orca, usage.receipt(self.codex))
        self.orca.rollback()
        self.assertEqual(self.report(self.codex)["total"]["totalTokens"], 56)
        measured = self.report(self.codex)["dispatches"]["x0"]
        self.assertEqual(usage.remote_row("x0", measured)["verifiedEffort"], "high")
        with self.assertRaises(ValueError):
            usage.remote_row("x0", dict(measured, verifiedEffort="invalid"))
        self.orca.execute("""UPDATE worker_dispatches SET start_options =
            json_remove(start_options, '$.launch.effective.effort') WHERE dispatch_id='x0'""")
        self.orca.commit()
        defaulted = self.report(self.codex)["dispatches"]["x0"]
        self.assertEqual(defaulted["totalTokens"], 56)
        self.assertNotIn("verifiedEffort", defaulted)
        for change in ("UPDATE worker_terminal_resources SET origin_dispatch_id='other'",
                       "UPDATE worker_terminal_resources SET terminal_handle='other'",
                       "UPDATE dispatch_contexts SET assignee_handle='terminal' WHERE id='c0'",
                       "UPDATE worker_dispatches SET start_options='{}'"):
            self.orca.execute(change)
            self.orca.commit()
            self.assertEqual(self.report(self.codex)["total"]["status"], "unknown")
            self.orca.execute("UPDATE worker_terminal_resources SET origin_dispatch_id='x0',terminal_handle='terminal'")
            self.orca.execute("UPDATE dispatch_contexts SET assignee_handle=NULL WHERE id='c0'")
            self.orca.execute("UPDATE worker_dispatches SET start_options=? WHERE dispatch_id='x0'",
                              (json.dumps(dict(launch=raw["launch"])),))
            self.orca.commit()
        another = "\n".join(records[1:]).replace("turn-x0", "turn-x1").replace("02.000Z", "03.000Z")
        path.write_text("\n".join(records) + "\n" + another + "\n")
        self.assertEqual(self.report(self.codex)["total"]["totalTokens"], 112)
        path.write_text("\n".join(records) + "\n" + another.replace("high", "low") + "\n")
        self.assertEqual(self.report(self.codex)["total"]["status"], "unknown")
        path.write_text("\n".join(records) + "\n" + another.replace("03.000Z", "09.000Z") + "\n")
        self.assertEqual(self.report(self.codex)["total"]["status"], "unknown")

    def test_admitted_effort_and_cache_limits(self):
        self.journal.execute("""UPDATE journal_submission_attempts
            SET payload_json=json_set(payload_json,'$.options.effort','high')""")
        self.journal.commit()
        for key, row in self.report(self.claude, self.codex)["dispatches"].items():
            self.assertEqual(usage.remote_row(key, row)["verifiedEffort"], "high")
        for extra in ({}, {"cache_read_input_tokens": None, "cache_creation_input_tokens": 0}):
            with self.assertRaises(usage.Unknown):
                usage.tokens(dict(extra, input_tokens=10, output_tokens=5), "claude")
        with self.assertRaises(usage.Unknown):
            usage.tokens(dict(input_tokens=10, output_tokens=5, cached_input_tokens=8,
                              cache_write_input_tokens=8), "codex")

    def test_codex_context_must_confirm_admitted_effort(self):
        self.journal.execute("""UPDATE journal_submission_attempts
            SET payload_json=json_set(payload_json,'$.options.effort','high')""")
        self.journal.commit()
        path, = self.root.glob("sessions/*/*/*/*.jsonl")
        original = path.read_text().splitlines()
        # The model selector may be explicit while effort is left to the client.
        self.codex["result"]["launch"]["effective"]["effort"] = None
        for actual in ("low", None):
            context = json.loads(original[1])
            if actual is None:
                del context["payload"]["effort"]
            else:
                context["payload"]["effort"] = actual
            for contexts in ([json.dumps(context)], [json.dumps(context), original[1]]):
                path.write_text("\n".join([original[0], *contexts, *original[2:]]) + "\n")
                row = self.report(self.codex)["dispatches"]["x0"]
                self.assertEqual(row["totalTokens"], 56)
                self.assertNotIn("verifiedEffort", row)
                self.assertNotIn("verifiedEffort", usage.remote_row("x0", row))

                self.assertEqual(row.get("conflict"), "effort" if actual == "low" else None)
                self.assertEqual(usage.remote_row("x0", row).get("conflict"), row.get("conflict"))

    def test_linked_provider_contradictions_are_distinct_from_missing_data(self):
        path, = self.root.glob("sessions/*/*/*/*.jsonl")
        records = path.read_text().splitlines()
        context = json.loads(records[1])
        context["payload"]["model"] = "different"
        records[1] = json.dumps(context)
        path.write_text("\n".join(records) + "\n")
        row = self.report(self.codex)["dispatches"]["x0"]
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(usage.remote_row("x0", row)["conflict"], "model")
        with self.assertRaises(ValueError):
            usage.remote_row("x0", dict(row, conflict="opaque"))
        path.unlink()
        self.assertNotIn("conflict", self.report(self.codex)["dispatches"]["x0"])

    def test_api_error_is_not_a_substituted_model_on_follow_up(self):
        path = self.root / "projects/-tmp-swarm-test/native-c.jsonl"
        records = [json.loads(line) for line in path.read_text().splitlines()]
        for name, api_error, expected in (("<synthetic>", False, None), ("other", True, None),
                                          ("other", False, "model")):
            records[6]["message"]["model"] = name
            records[6]["isApiErrorMessage"] = api_error
            path.write_text("".join(json.dumps(r) + "\n" for r in records))
            report = self.report(self.claude, follow_ups=True)["dispatches"]
            self.assertEqual(report["c1"]["status"], "unknown")
            self.assertEqual(report["c1"].get("conflict"), expected)

    def test_import_allowlist_and_integrity(self):
        measured = self.report(self.claude)["dispatches"]["c0"]
        raw = dict(measured, messages=["PRIVATE"], reason="PRIVATE")
        self.assertEqual(usage.remote_row("c0", raw), measured)
        for field, altered in (("totalTokens", 91), ("inputTokens", 0), ("cachedInputTokens", True),
                               ("cacheWriteTokens", -3), ("reasoningTokens", 8), ("status", "unknown"),
                               ("source", "estimate"), ("taskId", "path/to/file")):
            with self.assertRaises(ValueError, msg=field):
                usage.remote_row("c0", dict(raw, **{field: altered}))
        unknown = usage.result(usage.receipt(self.claude), reason="PRIVATE")
        self.assertNotIn("PRIVATE", json.dumps(usage.remote_row("c0", unknown)))

    def test_invalid_or_conflicting_input(self):
        for invalid in (-1, True, 3.5, None):
            with self.assertRaises(usage.Unknown):
                usage.tokens(dict(input_tokens=invalid, output_tokens=5), "codex")
        with self.assertRaises(usage.Unknown):
            usage.tokens(dict(input_tokens=10, output_tokens=5, total_tokens=16), "codex")
        with self.assertRaises(ValueError):
            self.report(self.codex, dict(usage.receipt(self.codex), model="conflict"))
        conflict = dict(usage.receipt(self.claude), dispatchId="c1", taskId="invalid")
        for rows in ([self.claude, conflict], [conflict, self.claude]):
            report = self.report(*rows, follow_ups=True)
            self.assertEqual(report["dispatches"]["c1"]["status"], "unknown")

    def test_cli_stdin(self):
        run = subprocess.run([sys.executable, "-B", str(SKILL / "usage.py"),
                              "--orca-dir", str(self.root), "--follow-ups", "-"],
                             input=json.dumps([self.claude, self.codex]), text=True,
                             capture_output=True, check=True)
        self.assertEqual(json.loads(run.stdout)["total"]["totalTokens"], 237)
        self.assertFalse(run.stderr)


if __name__ == "__main__":
    unittest.main()
