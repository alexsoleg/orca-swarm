#!/usr/bin/env python3
"""Read measured worker-turn tokens on the execution host. Never prints transcripts or prices."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import sys


FIELDS = ("inputTokens", "cachedInputTokens", "cacheWriteTokens", "outputTokens",
          "reasoningTokens", "totalTokens")
EFFORTS = ("low", "medium", "high", "xhigh")
SOURCES = {"codex": "codex.turn_token_usage", "claude": "claude.message.usage"}
SCOPE = ("Worker turns only. Input includes cache reads and writes. Output includes reasoning. "
         "Partial totals include observed usage only. Excludes coordinator and session-only "
         "overhead. These counts do not measure quota or billing.")


class Unknown(Exception):
    """Only constant, non-sensitive explanations may reach the report."""


def require(condition, reason):
    if not condition:
        raise Unknown(reason)


def check_model(worker, model):
    # Attribute a contradiction only after establishing the session, turn and workspace.
    if model and model != worker["model"]:
        worker["conflict"] = "model"
    require(model == worker["model"], "missing or different provider model")


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,127}", value):
        raise ValueError("Invalid worker identifier")
    return value


def provider_fields(row):
    """Keep installed agent IDs and opaque model selectors, including client defaults."""
    agent, model = identifier(row["agent"]), row.get("model")
    if agent.startswith("-"):
        raise ValueError("Invalid agent ID")
    if model is not None and (not isinstance(model, str) or not 1 <= len(model) <= 256
                              or model.startswith("-") or not model.isprintable()
                              or any(c.isspace() for c in model)):
        raise ValueError("Invalid model selector")
    return dict(agent=agent, model=model)


def receipt(raw):
    """Accept an Orca worker-start receipt or its minimal transport-safe projection."""
    if "result" in raw:
        result = raw["result"]
        if raw.get("ok") is not True:
            raise ValueError("Unconfirmed launch")
        effects = result["effects"]
        workspace, = [e["id"] for e in effects if e["kind"] == "worktree"]
        sessions = [e.get("sessionId") for e in effects
                    if e["kind"] == "terminal" and e.get("role") == "agent"]
        if len(sessions) > 1:
            raise ValueError("Ambiguous worker session")
        effective = result["launch"]["effective"]
        raw = dict(agent=effective["agent"], model=effective.get("model"), worktreeId=workspace,
                   taskId=result["taskId"], dispatchId=result["dispatchId"],
                   runId=result.get("serverRunId") or result["runId"], homeRunId=result["runId"],
                   sessionId=sessions[0] if sessions else None)
    row = {k: identifier(raw[k]) for k in ("runId", "taskId", "dispatchId")}
    return dict(row, **provider_fields(raw), homeRunId=identifier(raw.get("homeRunId", row["runId"])),
                worktreeId=raw["worktreeId"], sessionId=raw.get("sessionId"))


def orca_data():
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/orca"
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / "orca"
    desktop = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "orca"
    headless = Path.home() / ".orca"
    if not (desktop / "orchestration.db").is_file() and (headless / "orchestration.db").is_file():
        return headless
    return desktop


def database(path):
    # Do not use immutable=1 here. A live WAL may hold the latest completed turn.
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1))


def milliseconds(stamp):
    if stamp is None:
        return None
    dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return round((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp() * 1000)


def terminal_worker(db, row):
    """Only trust a fresh Codex terminal's own provider receipt, never its title or screen."""
    require(row["agent"] == "codex" and row["sessionId"] is None, "no linked worker session")
    match, = db.execute("""
        SELECT w.worktree_id, json_extract(r.resume_session,'$.providerSession.id'),
               json_extract(r.resume_session,'$.providerSession.transcriptPath'),
               json_extract(r.resume_session,'$.providerSession.cwd'),
               json_extract(w.start_options,'$.launch.effective.model'), d.status,
               json_extract(w.start_options,'$.launch.effective.effort'), d.dispatched_at, d.completed_at
        FROM dispatch_contexts d JOIN worker_dispatches w ON w.dispatch_id=d.id
        JOIN worker_terminal_resources r ON r.owner_dispatch_id=d.id
        WHERE d.id=? AND d.run_id=? AND d.task_id=? AND d.follow_up_of_dispatch_id IS NULL
          AND r.origin_dispatch_id=d.id AND json_array_length(r.prior_owner_dispatch_ids)=0
          AND r.worktree_id=w.worktree_id AND d.assignee_handle=r.terminal_handle
          AND w.agent_terminal_handle=r.terminal_handle
          AND NOT EXISTS (SELECT 1 FROM dispatch_contexts other
                          WHERE other.assignee_handle=d.assignee_handle AND other.id<>d.id)
          AND json_extract(r.resume_session,'$.agent')='codex'
          AND json_extract(w.start_options,'$.launch.effective.agent')='codex'
          AND EXISTS (SELECT 1 FROM json_each(w.effects) e
                      WHERE json_extract(e.value,'$.kind')='terminal'
                        AND json_extract(e.value,'$.role')='agent'
                        AND json_extract(e.value,'$.action')='created')
    """, (row["dispatchId"], row["runId"], row["taskId"])).fetchall()
    workspace, native, transcript, cwd, model, state, effort, start, end = match
    log = Path(transcript)
    require(workspace == row["worktreeId"] and cwd == workspace.split("::", 1)[1]
            and model == row["model"] and log.is_absolute() and log.name.startswith("rollout-")
            and log.name.endswith("-" + identifier(native) + ".jsonl")
            and len(log.parents) > 3 and log.parents[3].name == "sessions",
            "unverified terminal provider session")
    require((effort is None or effort in EFFORTS) and start, "unconfirmed terminal launch")
    return dict(row, native=native, log=log, settled=state == "completed" and end is not None,
                effort=effort, start=milliseconds(start), end=milliseconds(end))


def chain(db, row):
    """Only follow an unbroken sequence of dispatches in one dedicated local session."""
    params = (row["dispatchId"], row["runId"], row["taskId"])
    hit = db.execute("""SELECT assignee_orca_session_id FROM dispatch_contexts
                        WHERE id=? AND run_id=? AND task_id=?""", params).fetchone()
    if not hit:
        # A paired execution host may only have a remote attachment. Without local dispatch
        # windows this is usable solely for a dedicated, single-turn session.
        home = (row["dispatchId"], row.get("homeRunId", row["runId"]), row["taskId"])
        hit = db.execute("""SELECT worktree_id, effects FROM remote_dispatch_attachments
                            WHERE dispatch_id=? AND home_run_id=? AND task_id=?""", home).fetchone()
        require(hit and hit[0] == row["worktreeId"], "no matching dispatch on this host")
        session, = [e["sessionId"] for e in json.loads(hit[1]) if e["kind"] == "terminal"
                    and e.get("role") == "agent" and e.get("action") == "created"]
        rows = [(*params, hit[0], None, None, None)]
    else:
        session = hit[0]
        if not session:
            return {row["dispatchId"]: terminal_worker(db, row)}
        rows = db.execute("""
            SELECT d.id, d.run_id, d.task_id, w.worktree_id, d.follow_up_of_dispatch_id,
                   d.dispatched_at, d.completed_at
            FROM dispatch_contexts d LEFT JOIN worker_dispatches w ON w.dispatch_id=d.id
            WHERE d.assignee_orca_session_id=? ORDER BY d.dispatched_at
        """, (session,)).fetchall()
    require(session and row["sessionId"] in (None, session) and rows, "unverified worker session")
    workers = {}
    for dispatch, run, task, workspace, parent, start, end in rows:
        require(run == row["runId"] and workspace == row["worktreeId"]
                and (parent in workers if workers else parent is None), "shared or unrelated session")
        workers[identifier(dispatch)] = dict(row, sessionId=session, dispatchId=dispatch, parent=parent,
                                             taskId=identifier(task), rootDispatchId=identifier(rows[0][0]),
                                             start=milliseconds(start), end=milliseconds(end))
    return workers


def link_turns(db, workers):
    """Project only identifiers, model, timestamps and account root from Orca's local metadata."""
    row = next(iter(workers.values()))
    session, agent = row["sessionId"], row["agent"]
    record = db.execute("""
        SELECT json_extract(record_json,'$.location.workspaceId'),
               json_extract(record_json,'$.location.executionHostId'),
               json_extract(record_json,'$.provider'), json_extract(record_json,'$.accountHome.path'),
               json_array_length(record_json,'$.providerHandleChain'),
               json_extract(record_json,'$.providerHandleChain[0].origin'),
               json_extract(record_json,'$.providerHandleChain[0].handle')
        FROM agent_session_records WHERE session_id=?
    """, (session,)).fetchone()
    require(record and record[:3] == (row["worktreeId"], "local", agent)
            and record[4:6] == (1, "created"), "session or workspace mismatch")
    handle = json.loads(record[6])
    require(agent in ("codex", "claude") and handle["provider"] == agent, "unsupported provider")
    native = identifier(handle["threadId" if agent == "codex" else "sessionId"])
    attempts = db.execute("""
        SELECT submitted_at, json_extract(payload_json,'$.providerItemId'),
               json_extract(payload_json,'$.options.model'), json_extract(payload_json,'$.source.kind'),
               json_extract(payload_json,'$.origin'), json_extract(payload_json,'$.options.effort')
        FROM journal_submission_attempts WHERE session_id=? AND current=1 AND dispatch_state='accepted'
    """, (session,)).fetchall()
    turns = db.execute("""
        SELECT provider_turn_id, turn_completed_at FROM journal_items
        WHERE session_id=? AND kind='turn' AND root=1 AND hidden=0
    """, (session,)).fetchall()
    journal = dict(turns)
    require(len(workers) <= len(turns) == len(journal) <= len(attempts)
            and (len(turns) == 1 or all(w["start"] is not None for w in workers.values())),
            "ambiguous or missing worker turns")
    linked = {}
    for at, item, model, source, origin, effort in attempts:
        # A group message can open another turn or steer an existing one. Require every
        # agent admission and its exact provider turn to belong to one dispatch window.
        matches = [w for w in workers.values() if (w["start"] is None or w["start"] <= at)
                   and (w["end"] is None or at <= w["end"])]
        require(len(matches) == 1 and source == "agent" and origin == "host",
                "ambiguous dispatch admission")
        worker = matches[0]
        worker.setdefault("admittedEfforts", set()).add(effort)
        parts = item.split(":")
        require(len(parts) >= 3 and parts[:2] == [agent, native] and parts[2] in journal
                and linked.get(parts[2], worker) is worker, "provider turn mismatch")
        check_model(worker, model)
        worker.setdefault("turns", set()).add(parts[2])
        linked[parts[2]] = worker
    require(linked.keys() == journal.keys() and all(w.get("turns") for w in workers.values()),
            "unassigned provider turns")
    for worker in workers.values():
        worker["complete"] = all(journal[t] is not None for t in worker["turns"])
        if len(worker["admittedEfforts"] - {None}) > 1:
            worker["conflict"] = "effort"
        if agent == "claude" and len(worker["admittedEfforts"]) == 1:
            effort = next(iter(worker["admittedEfforts"]))
            if effort in EFFORTS:
                worker["verifiedEffort"] = effort
    return Path(record[3]), native, linked


def tokens(data, agent):
    require(agent in SOURCES, "unsupported provider")
    if agent == "claude":
        cached = data.get("cache_read_input_tokens")
        write = data.get("cache_creation_input_tokens")
        require(cached is not None and write is not None, "missing Claude cache counters")
        reasoning = (data.get("output_tokens_details") or {}).get("thinking_tokens")
    else:
        cached = data.get("cached_input_tokens")
        write = data.get("cache_write_input_tokens")
        reasoning = data.get("reasoning_output_tokens")
    inp, out = data["input_tokens"], data["output_tokens"]
    require(all(type(n) is int and n >= 0 for n in (inp, out))
            and all(n is None or (type(n) is int and n >= 0) for n in (cached, write, reasoning)),
            "invalid provider counters")
    if agent == "claude":
        inp += cached + write
    require((cached or 0) + (write or 0) <= inp and (reasoning or 0) <= out
            and data.get("total_tokens", inp + out) == inp + out, "inconsistent provider counters")
    return dict(zip(FIELDS, (inp, cached, write, out, reasoning, inp + out)))


def add(counts):
    rows = list(counts)
    return {f: sum(r[f] for r in rows) if rows and all(r[f] is not None for r in rows)
            else None for f in FIELDS}


def codex(home, native, cwd, turns, terminal=None):
    # Only open the exact provider thread. No full-text or most-recent-session search.
    if terminal:
        path = terminal["log"]
    else:
        path, = (home / "sessions").glob("????/??/??/rollout-*-" + native + ".jsonl")
    confirmed, finished, totals = set(), set(), {}
    with path.open(encoding="utf-8") as stream:
        first = json.loads(next(stream))
        require(first["type"] == "session_meta" and first["payload"]["id"] == native
                and first["payload"]["cwd"] == cwd, "wrong Codex thread")
        for line in stream:
            record = json.loads(line)
            if terminal and record["type"] == "event_msg":
                body = record["payload"]
                if body["type"] == "task_started":
                    turn, at = body["turn_id"], milliseconds(record["timestamp"])
                    # Orca's dedicated terminal receives group messages as additional prompts.
                    # Reject any reuse, nested turn, or prompt outside the proven assignment.
                    require(turn not in turns and finished == turns.keys() and terminal["start"] <= at
                            and (terminal["end"] is None or at <= terminal["end"])
                            and body["turn_attribution"]["root_turn_id"] == turn, "unlinked terminal turn")
                    turns[turn] = terminal
                elif body["type"] == "task_complete" and body["turn_id"] in turns:
                    finished.add(body["turn_id"])
            if record["type"] not in ("turn_context", "token_usage_record"):
                continue
            body = record["payload"]
            turn = body["turn_id"]
            if turn not in turns:
                require(not terminal, "unlinked terminal turn")
                continue
            if record["type"] == "turn_context":
                worker = turns[turn]
                require(body["cwd"] == cwd, "wrong Codex context")
                check_model(worker, body["model"])
                if terminal and terminal["effort"] is not None and body.get("effort") != terminal["effort"]:
                    if body.get("effort"):
                        worker["conflict"] = "effort"
                    raise Unknown("unverified terminal effort")
                if not terminal:
                    worker.setdefault("contextEfforts", set()).add(body.get("effort"))
                confirmed.add(turn)
            else:
                require(body["thread_id"] == native, "wrong Codex usage owner")
                # This is cumulative *within* a turn. Never sum snapshots or thread totals.
                current = tokens(body["turn_token_usage"], "codex")
                require(turn not in totals or current["totalTokens"] >= totals[turn]["totalTokens"],
                        "inconsistent Codex snapshots")
                totals[turn] = current
    if terminal:
        require(turns and turns.keys() == confirmed, "missing terminal turn context")
        terminal.update(turns=confirmed, complete=terminal["settled"] and finished == confirmed,
                        verifiedEffort=terminal["effort"])
    else:
        # Admission alone cannot establish Codex effort. All observed contexts must agree.
        for worker in turns.values():
            observed = worker.get("contextEfforts", set())
            if len((observed | worker.get("admittedEfforts", set())) - {None}) > 1:
                worker["conflict"] = "effort"
            if len(observed) == 1 and observed == worker.get("admittedEfforts") and worker["turns"] <= confirmed:
                effort = next(iter(observed))
                if effort in EFFORTS:
                    worker["verifiedEffort"] = effort
    return {t: counts for t, counts in totals.items() if t in confirmed}


def claude(home, native, cwd, turns):
    project = re.sub("[^a-zA-Z0-9]", "-", cwd)
    path = home / "projects" / project / (native + ".jsonl")
    turn, messages = None, {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            kind = row.get("type")
            if kind not in ("user", "assistant") or row.get("isSidechain"):
                continue
            require(row["sessionId"] == native and row["cwd"] == cwd, "wrong Claude session")
            if kind == "user":
                # Tool results are also user records. Only a new prompt starts a turn.
                if row.get("turnPromptId") or row["uuid"] in turns:
                    turn = row["uuid"]
                continue
            require(turn in turns, "unlinked Claude turn")
            msg = row["message"]
            require(not row.get("isApiErrorMessage") and msg.get("model") != "<synthetic>",
                    "Claude usage unavailable for an error message")
            require(msg["id"], "missing Claude message ID")
            check_model(turns[turn], msg["model"])
            counts = tokens(msg["usage"], "claude")
            # One API message may be repeated once per streamed content block.
            previous = messages.setdefault(msg["id"], (turn, counts))
            require(previous == (turn, counts), "conflicting Claude message counters")
    return {t: add(c for owner, c in messages.values() if owner == t) for t in turns}


def result(row, counts=None, reason=None):
    data = dict(runId=row["runId"], taskId=row["taskId"], **provider_fields(row))
    data.update(rootDispatchId=row.get("rootDispatchId", row["dispatchId"]),
                status="unknown", source=None, reason=reason, **add([]))
    if row.get("conflict") in ("model", "effort"):
        data["conflict"] = row["conflict"]
    if data["agent"] in SOURCES and data["model"] is not None and counts and counts["totalTokens"] is not None:
        data.update(counts, source=SOURCES[data["agent"]],
                    status="measured" if row["complete"] else "partial",
                    reason=None if row["complete"] else "turn in progress")
        if row.get("verifiedEffort") and row["complete"]:
            data["verifiedEffort"] = row["verifiedEffort"]
    return data


def remote_row(key, row):
    """Validate a host's dispatch counters and discard any untrusted free text or extra fields."""
    try:
        worker = {k: identifier(row[k]) for k in ("runId", "rootDispatchId", "taskId")}
        worker.update(provider_fields(row), dispatchId=identifier(key), complete=row["status"] == "measured")
        if "conflict" in row:
            require(worker["agent"] in SOURCES and row["conflict"] in ("model", "effort"),
                    "invalid provider conflict")
            worker["conflict"] = row["conflict"]
        if "verifiedEffort" in row:
            require(worker["complete"] and worker["agent"] in SOURCES
                    and row["verifiedEffort"] in EFFORTS, "invalid provider effort")
            worker["verifiedEffort"] = row["verifiedEffort"]
        if row["status"] == "unknown":
            require(row.get("source") is None and all(row.get(k) is None for k in FIELDS), "unexpected counts")
            return result(worker, reason="remote counters unavailable")
        require(row["status"] in ("partial", "measured") and worker["agent"] in SOURCES
                and worker["model"] is not None and type(row["totalTokens"]) is int, "invalid usage status")
        # Remote inputs, unlike raw Claude counters, already include cache reads and writes.
        counts = tokens(dict(input_tokens=row["inputTokens"], output_tokens=row["outputTokens"],
                             total_tokens=row["totalTokens"], cached_input_tokens=row.get("cachedInputTokens"),
                             cache_write_input_tokens=row.get("cacheWriteTokens"),
                             reasoning_output_tokens=row.get("reasoningTokens")), "codex")
        clean = result(worker, counts)
        require(clean["source"] == row["source"], "unverified usage source")
        return clean
    except (Unknown, KeyError, ValueError, TypeError, AttributeError):
        raise ValueError("Invalid remote dispatch counters") from None


def aggregate(rows):
    rows = list(rows)
    observed = [r for r in rows if r["status"] != "unknown"]
    status = ("unknown" if not observed else "measured"
              if all(r["status"] == "measured" for r in rows) else "partial")
    return dict(add(observed), status=status, dispatchCount=len(rows), observedCount=len(observed))


def summarize(dispatches):
    """Aggregate already de-duplicated dispatch rows, including sanitized remote results."""
    def groups(key):
        buckets = {}
        for row in dispatches.values():
            buckets.setdefault(row[key], []).append(row)
        return {k: aggregate(v) for k, v in buckets.items()}
    return dict(scope=SCOPE, dispatches=dispatches, tasks=groups("taskId"),
                agents=groups("rootDispatchId"), providers=groups("agent"),
                total=aggregate(dispatches.values()))


def report(receipts, *, orca_dir=None, follow_ups=False):
    """Read each requested dispatch once. Missing or unverifiable evidence is never zero."""
    rows, output, owners = {}, {}, {}
    for raw in receipts:
        row = receipt(raw)
        previous = rows.setdefault(row["dispatchId"], row)
        if previous.get("sessionId") is None:
            previous["sessionId"] = row["sessionId"]
        if previous != dict(row, sessionId=row["sessionId"] or previous["sessionId"]):
            raise ValueError("Conflicting receipts for one dispatch")
    for key, row in rows.items():
        workers = {key: row}
        try:
            require(row["agent"] in SOURCES, "no usage reader for this agent")
            require(row["model"] is not None, "no model selected")
            base = Path(orca_dir) if orca_dir is not None else orca_data()
            with database(base / "orchestration.db") as db:
                chain_rows = chain(db, row)
            workers = {key: chain_rows[key]}
            if follow_ups:
                # An explicit receipt must be verified on its own merits. Never overwrite its
                # failure with an inferred row from an ancestor in the same session.
                for dispatch, candidate in chain_rows.items():
                    if dispatch not in rows and candidate["parent"] in workers:
                        workers[dispatch] = candidate
            cwd = row["worktreeId"].split("::", 1)[1]
            if "log" in workers[key]:
                native = workers[key]["native"]
                counts = codex(None, native, cwd, {}, terminal=workers[key])
            else:
                with database(base / "agent-session-domain.db") as db:
                    home, native, turns = link_turns(db, chain_rows)
                counts = (codex if row["agent"] == "codex" else claude)(home, native, cwd, turns)
            for dispatch, worker in workers.items():
                for turn in worker["turns"]:
                    identity = (row["agent"], native, turn)
                    owners.setdefault(identity, []).append(dispatch)
                totals = add(counts[t] for t in worker["turns"]) if worker["turns"] <= counts.keys() else None
                output[dispatch] = result(worker, totals, "missing provider counters")
            continue
        except Unknown as exc:
            reason = str(exc)
        except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, AttributeError,
                IndexError, StopIteration, OverflowError):
            reason = "provider or Orca metadata unavailable or unsupported"
        for dispatch, worker in workers.items():
            output[dispatch] = result(worker, reason=reason)
    for matches in owners.values():
        if len(matches) > 1:
            for key in matches:
                output[key] = result(dict(output[key], dispatchId=key), reason="duplicate turn")
    return summarize(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--orca-dir", type=Path, help="host directory containing Orca's local databases")
    parser.add_argument("--follow-ups", action="store_true", help="include linked follow-up dispatches")
    parser.add_argument("receipts", nargs="+", help="worker JSON files or - for stdin (object or array)")
    args = parser.parse_args()
    try:
        rows = []
        for name in args.receipts:
            raw = json.load(sys.stdin) if name == "-" else json.loads(Path(name).read_text(encoding="utf-8"))
            rows.extend(raw if isinstance(raw, list) else [raw])
        print(json.dumps(report(rows, orca_dir=args.orca_dir, follow_ups=args.follow_ups), indent=2))
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        sys.exit("Invalid or conflicting worker receipts")


if __name__ == "__main__":
    main()
