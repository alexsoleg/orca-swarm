#!/usr/bin/env python3
"""Private per-run team board. Only explicit handoffs and monitor alerts send Orca mail."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

import monitor
from verify import require

FINAL = {"done", "failed", "unverified"}


def cli():
    return os.environ.get("ORCA_CLI_COMMAND") or ("orca-dev" if os.environ.get("ORCA_DEV_REPO_ROOT")
            else "orca-ide" if sys.platform.startswith("linux") else "orca")


def read_orca(*args):
    r = subprocess.run([cli(), *args, "--json"], text=True, encoding="utf-8", capture_output=True, timeout=40)
    require(not r.returncode, "Orca read failed: " + " ".join(args[:2]))
    doc = json.loads(r.stdout)
    require(doc.get("ok") is True, "Orca read not confirmed")
    return doc["result"]


def atomic(dest, data):
    with tempfile.NamedTemporaryFile(dir=dest.parent, mode="w", encoding="utf-8", delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, dest)


def assignment(row):
    model = row.get("model", "unknown") or "client default"
    effort = row.get("effort", "unknown") or "client default"
    return f"agent {row.get('agent', 'unknown')}, model {model}, effort {effort}"


def render(doc, shared=False):
    def cell(value):
        return str(value).replace("\n", " ").replace("|", "\\|").replace("<", "&lt;").replace(">", "&gt;")
    lines = ["# Orca Swarm · " + doc["run"], "", "Closed" if doc["closed"] else "Open", "",
             "| Task | Requested agent and settings | Machine | State | Waiting for | Tokens |",
             "|---|---|---|---|---|---:|"]
    for name, row in doc["members"].items():
        fields = [name, assignment(row), row["host"], row["state"], ", ".join(row["waiting"]),
                  row.get("totalTokens") if row.get("totalTokens") is not None else "unknown"]
        lines.append("| " + " | ".join(map(cell, fields)) + " |")
    if doc.get("deferred"):
        assigned = doc.get("deferredAgents", {})
        tasks = [f"{t} ({assigned[t]})" if t in assigned else t for t in doc["deferred"]]
        lines += ["", "Deferred: " + ", ".join(map(cell, tasks))]
    lines += ["", "## Recent team decisions (UTC)" if shared else "## Team log (UTC)", ""]
    entries = doc["events"]
    if shared:
        entries = [e for e in entries if e["to"] == "@all" and e["kind"] in ("post", "note")]
        if len(entries) > 10:
            lines.append("Earlier decisions available from the chair.")
        entries = entries[-10:]
    for e in entries:
        when = time.strftime("%H:%M:%S", time.gmtime(e["time"]))
        content = cell(e["text"])
        if shared and len(content) > 450:
            content = "[long entry, ask the chair for the full text before acting]"
        lines.append(f"- {e['seq']} · {when} · {cell(e['by'])} → {cell(e['to'])} · {cell(e['kind'])} · {content}")
    return "\n".join(lines) + "\n"


def private(path):
    s = path.stat()
    require(path.is_dir() and not path.is_symlink() and s.st_uid == os.getuid() and not s.st_mode & 0o077,
            "use an owned private board directory (0700)")


def snapshot(path):
    path = Path(path)
    private(path)
    return json.loads((path / "state.json").read_text(encoding="utf-8"))


@contextmanager
def edit(path, initial=None, wake=True, *, skip_closed=False):
    path = Path(path)
    private(path)
    with (path / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = snapshot(path) if initial is None else initial
        if skip_closed and doc["closed"]:
            # An alert can race with closure between diagnosis and acquiring this lock.
            yield None
            return
        require(not doc["closed"], "board closed")
        yield doc
        atomic(path / "state.json", json.dumps(doc, ensure_ascii=False))
        atomic(path / "board.md", render(doc))
    if wake:
        monitor.arm(path)


def event(doc, by, kind, text, to="@all", key=None):
    require(isinstance(text, str) and text.strip() and len(text) <= 4000, "use 1–4000 characters")
    if key:
        require(not any(e.get("key") == key for e in doc["events"]), "duplicate event, inspect original")
    item = dict(seq=len(doc["events"]) + 1, time=time.time(), by=by, to=to, kind=kind, text=text)
    if by in doc["members"]:
        m = doc["members"][by]
        item.update(dispatch=m.get("dispatch"), task=m.get("task"))
    if key:
        item["key"] = key
    doc["events"].append(item)
    return item["seq"]


def init(path, run, timeout=900):
    require(re.fullmatch(r"run_[a-zA-Z0-9_-]+", run) and 1 <= timeout <= 86400, "invalid run or idle timeout")
    require(read_orca("orchestration", "run-current", "--environment", "local")["runId"] == run,
            "bind a dedicated local Run first")
    path.mkdir(mode=0o700, parents=True, exist_ok=False)
    initial = dict(run=run, members={}, events=[], closed=False, timeout=timeout, deferredAgents={})
    with edit(path, initial, wake=False) as doc:
        event(doc, "chair", "open", run)


def reconcile(path, name, request=None):
    """Recover a verified receipt after interruption. Never repeat worker-start."""
    from launch import identify
    with edit(path) as doc:
        m = doc["members"][name]
        require(m["state"] in ("pending", "uncertain"), "already registered")
        folder = path / ("job-" + name)
        if not request:
            response = json.loads((folder / "receipt.json").read_text(encoding="utf-8"))
        else:
            location = ("--environment", "local") if m["host"] == "local" else ("--on", m["host"])
            record = read_orca("orchestration", "request-show", *location, "--request", request)
            require(record["requestId"] == request and record["method"] == "orchestration.workerStart"
                    and record["state"] == "completed", "no confirmed worker-start receipt")
            result = record["receipt"]
            if m["host"] != "local":
                home = read_orca("orchestration", "worker-show", "--dispatch", result["dispatchId"],
                                 "--environment", "local")
                require((home["runId"], home["dispatchId"], home["taskId"]) ==
                        (doc["run"], result["dispatchId"], result["taskId"]), "unlinked server receipt")
                result = dict(result, serverRunId=result["runId"], runId=doc["run"])
            response = {"ok": True, "result": result}
        outcome = identify(response, doc["run"], dict(m, task=name, repoId=m["repo"]), m.get("existing"))
        require(not any(a.get("dispatch") == outcome["dispatch"] for a in doc["members"].values()),
                "duplicate dispatch")
        if request:
            atomic(folder / "recovered.json", json.dumps(response))
        m.update(outcome, updated=time.time())
        event(doc, name, m["state"], "Verified saved launch receipt")


def resolve_absent(path, name, proof, incomplete=False):
    """Release a dispatchless reservation only on operator-verified non-execution."""
    require(len(proof.strip()) >= 16, "record the specific proof that no worker started")
    with edit(path) as doc:
        m = doc["members"][name]
        require(m["state"] in ("pending", "uncertain") and not m.get("dispatch"), "not a dispatchless reservation")
        # A live launch holds this advisory lock until it has recorded the outcome.
        with (path / ("launch-" + name + ".lock")).open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(read_orca("orchestration", "run-current", "--environment", "local")["runId"] == doc["run"],
                    "wrong current run")
            roster = read_orca("orchestration", "worker-list", "--environment", "local",
                               "--run", doc["run"], "--include-remote")
            known = {m["dispatch"] for m in doc["members"].values() if m.get("dispatch")}
            require(not roster.get("truncated") and all(w["dispatchId"] in known for w in roster["workers"]),
                    "unmatched Orca dispatch, reconcile first")
            receipt = path / ("job-" + name) / "receipt.json"
            if receipt.exists() and receipt.stat().st_size:
                raw = receipt.read_text(encoding="utf-8")
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    # An interrupted write is never proof. Only the operator can attest non-execution.
                    require(incomplete and not re.search(r'dispatchId|ctx_|"ok"\s*:\s*true', raw),
                            "incomplete receipt, recover the mutation or verify non-execution separately")
                    event(doc, "chair", "incomplete-receipt", name + " · original retained", to="chair")
                else:
                    require(data.get("ok") is False and not (data.get("result") or {}).get("dispatchId"),
                            "inspect and reconcile the existing receipt")
            m.update(state="failed", stopReason=None, updated=time.time())
            event(doc, "chair", "confirmed-no-start", name + " · " + proof, to="chair")


def evidence(doc, m):
    # Older, fully pinned boards compared the entire launch settings object.
    # A defaulted setting always requires the newer verified launch marker.
    if "launchAgent" in m or m["model"] is None or m["effort"] is None:
        require(m.get("launchAgent") == m["agent"] and m["agent"], "unverified launch agent")

    def show(host, run):
        r = read_orca("orchestration", "worker-show", "--dispatch", m["dispatch"], "--environment", host)
        require((r["runId"], r["taskId"], r["dispatchId"]) == (run, m["task"], m["dispatch"]),
                "wrong settlement identity")
        settings = r.get("settings") or {}
        require(isinstance(settings, dict), "invalid settlement settings")
        for info in (r, settings.get("requested"), settings.get("effective"), settings.get("runtime")):
            if info is not None:
                require(isinstance(info, dict) and info.get("agent", m["agent"]) == m["agent"],
                        "wrong settlement agent")
        return r
    local = show("local", doc["run"])
    execution = local
    if m["host"] != "local":
        execution = show(m["host"], m["executionRun"])
        if execution["state"] in ("failed", "succeeded"):
            require(execution["state"] == local["state"], "servers disagree on outcome")
    require(execution.get("workspace") == m["workspace"], "wrong settlement workspace")
    return execution


def state(path, name, status, note, waiting=(), reason=None, dispatch=None):
    with edit(path) as doc:
        member = doc["members"][name]
        require(member["state"] not in FINAL or member["state"] == "unverified" and status == "done",
                "settled task")
        require(dispatch and dispatch == member.get("dispatch"), "dispatch mismatch")
        require(status in FINAL or status in ("active", "blocked"), "invalid status")
        require(all(a in doc["members"] and a != name for a in waiting), "invalid dependency")
        require(not waiting or status == "blocked", "only blocked workers can wait")
        require(not reason or status == "blocked" and reason in ("lost", "exited", "start-blocked", "finished"),
                "stop reasons are for escalations only")
        if status == "blocked" and member.get("stopReason"):
            reason = reason or member["stopReason"]
        if status == "active" and member.get("stopReason"):
            require(evidence(doc, member)["state"] == "ready", "launch not ready")
        if status in FINAL:
            r = evidence(doc, member)
            require(r["state"] == ("failed" if status == "failed" else "succeeded"), "outcome mismatch")
            if status == "done":
                runtime = (r.get("settings") or {}).get("runtime") or {}
                proof = member.get("providerEvidence", {})
                require(not member.get("extraSettings"), "unrecognised launch settings, record unverified")
                require(not member.get("providerConflict"), "conflicting provider evidence")
                for key in ("model", "effort"):
                    # Either source may fill a gap. Neither can override a contradiction.
                    values = [s[key] for s in (runtime, proof) if s.get(key) is not None]
                    if member[key] is not None:
                        require(values and all(v == member[key] for v in values),
                                "missing or changed runtime model/effort")
                if member.get("role") != "fable":
                    require("fable" not in str(runtime.get("model")).lower(), "Fable is advisory only")
        if (member["state"], set(member["waiting"]), member.get("stopReason")) != (status, set(waiting), reason):
            member["epoch"] = member.get("epoch", 0) + 1
        member.update(state=status, updated=time.time(), waiting=list(waiting), stopReason=reason)
        event(doc, name, status, note)


def monitor_data(doc):
    tasks = [dict(id=a, dispatch=m.get("dispatch"), status={"pending":"active","uncertain":"blocked"}.get(
                  m["state"], m["state"]), updated=m["updated"], deadline=m.get("deadline"),
                  idle=doc["timeout"], waits_for=m["waiting"], stopReason=m.get("stopReason"),
                  epoch=m.get("epoch", 0))
             for a, m in doc["members"].items()]
    return dict(closed=doc["closed"], tasks=tasks)


def monitor_snapshot(path):
    return monitor_data(snapshot(path))


def delivery(run, dispatch):
    help_text = subprocess.run([cli(), "orchestration", "send", "--help"], capture_output=True,
                               encoding="utf-8", timeout=15)
    require(help_text.returncode == 0 and "--to" in help_text.stdout, "unknown Orca send capabilities")
    if "--delivery" in help_text.stdout:
        return ["--delivery", "immediate"]
    # Older coordinators (1.4.278) have only queued delivery. Check the
    # home record immediately before sending. Never retry a failed send.
    dest = read_orca("orchestration", "worker-show", "--dispatch", dispatch, "--environment", "local")
    require((dest["runId"], dest["dispatchId"], dest["state"]) == (run, dispatch, "ready"),
            "legacy delivery requires a live dispatch in this run")
    return []


def send(path, run, seq, target, verb, title, body, suffix="", expected=None):
    # Persist a one-shot intent first. Unknown delivery must be reconciled, never retried blindly.
    folder = Path(path) / f"send-{seq}{suffix}"
    folder.mkdir(mode=0o700)
    source = folder / "message.txt"
    atomic(source, body)
    cmd = [cli(), "orchestration", verb, "--environment", "local"]
    if verb == "reply":
        cmd += ["--id", target]
    else:
        cmd += ["--run", run, "--to", target, "--subject", title, "--type", "handoff"]
        if title.startswith("Monitor "):
            cmd += ["--priority", "high"]
    result = "unconfirmed"
    try:
        if target.startswith("dispatch:"):
            cmd += delivery(run, target.split(":", 1)[1])
        cmd += ["--body-file", str(source), "--json"]
        with (folder / "receipt.json").open("x", encoding="utf-8") as out, (folder / "error.log").open("x", encoding="utf-8") as err:
            proc = subprocess.run(cmd, stdout=out, stderr=err, timeout=60)
        response = json.loads((folder / "receipt.json").read_text(encoding="utf-8"))
        detail = response.get("result") or {}
        error = response.get("error") or {}
        if error.get("code") == "recipient_busy" and (error.get("data") or {}).get("effectsApplied") is False:
            result = "refused-busy"
        if (not proc.returncode and response.get("ok") is True
                and (expected is None or detail.get("recipients") == expected)):
            result = "accepted"
    except (OSError, KeyError, TypeError, AttributeError, ValueError, subprocess.TimeoutExpired):
        pass
    with edit(path, wake=False) as doc:
        event(doc, "orca", result, f"#{seq} · {folder.name}/receipt.json", to=target)
    require(result == "accepted", f"check {folder} before any recovery")
    return seq


def monitor_alert(path, key, kind, task_ids, message):
    before = snapshot(path)
    if before["closed"]:
        return False
    # One targeted read per due incident, outside the board lock. No inbox polling.
    if kind in ("idle", "timeout") and len(task_ids) == 1:
        member = before["members"][task_ids[0]]
        if member.get("workspace") and member.get("dispatch") and not any(
                e.get("key") == "alert:" + key for e in before["events"]):
            try:
                status = evidence(before, member)
                if status["state"] in ("succeeded", "failed"):
                    message = f"{task_ids[0]} already {status['state']} in Orca. Reconcile this board entry."
                    kind = "settlement"
                else:
                    summary = [str(status.get(k)) for k in ("state", "activity", "liveness")
                               if re.fullmatch(r"[a-z_-]{1,32}", str(status.get(k)))]
                    message += " Orca status: " + ", ".join(summary)
            except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError):
                message += " Current Orca status unavailable."
    with edit(path, wake=False, skip_closed=True) as doc:
        if doc is None or any(e.get("key") == "alert:" + key for e in doc["events"]):
            return False
        if key not in {a["key"] for a in monitor.diagnose(monitor_data(doc))["alerts"]}:
            return False
        seq = event(doc, "monitor", kind, message, "chair", "alert:" + key)
        run = doc["run"]
    try:
        send(path, run, seq, "run:" + run, "send", "Monitor " + kind, message)
    except (ValueError, OSError):
        # The durable board alert remains visible even if the native wake is unavailable.
        pass
    return True


def post(path, by, text, to=None, key=None, dispatch=None, reply=None):
    require(all(v is None or isinstance(v, str) and v.strip() for v in (to, reply)), "empty destination")
    require(not (reply and to), "reply and send are separate actions")
    targets = []
    expected = None
    with edit(path, wake=by != "chair") as doc:
        run = doc["run"]
        members = doc["members"]
        if by != "chair":
            actor = members[by]
            require(actor["state"] in ("active", "blocked") and dispatch and actor.get("dispatch") == dispatch
                    and not actor.get("stopReason"),
                    "unknown or inactive sender")
            actor["updated"] = time.time()
        if reply or to:
            require(key and re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", key), "provide a unique --key")
        if reply:
            require(re.fullmatch(r"msg_[\w-]+", reply), "expected an Orca message id")
            target = reply
        elif to == "chair":
            target = "run:" + run
        elif to == "@all":
            require(read_orca("orchestration", "run-current", "--environment", "local")["runId"] == run,
                    "wrong current run for broadcast")
            roster = read_orca("orchestration", "worker-list", "--environment", "local", "--run", run,
                               "--include-remote")
            require(not roster.get("truncated"), "incomplete roster, do not broadcast")
            live = {w["dispatchId"] for w in roster["workers"]
                    if w.get("outcome") == "in_progress" or w.get("state") == "ready"}
            registered = {m["dispatch"] for m in members.values() if m["state"] in ("active", "blocked")
                          and not m.get("stopReason")}
            require(live and live == registered, "reconcile roster before broadcasting")
            # Orca's @all is local. For a mixed roster address each live
            # dispatch exactly once and keep a separate receipt per delivery.
            if any(m["host"] != "local" and m.get("dispatch") in live for m in members.values()):
                targets = ["dispatch:" + d for d in sorted(live)]
                target = None
            else:
                target = "@all"
                expected = len(live)
        elif to:
            require(members[to]["state"] in ("active", "blocked")
                    and not members[to].get("stopReason"), "recipient unavailable")
            target = "dispatch:" + members[to]["dispatch"]
        else:
            target = None
        seq = event(doc, by, "reply" if reply else "post" if to else "note", text, to or reply or "@all",
                    "post:" + key if key else None)
    title = f"Swarm {run} #{seq} · {by}"
    if target:
        return send(path, run, seq, target, "reply" if reply else "send", title, text, expected=expected)
    failed = []
    for i, recipient in enumerate(targets, 1):
        try:
            send(path, run, seq, recipient, "send", title, text, suffix=f"-{i}")
        except (OSError, ValueError):
            failed.append(recipient)
    require(not failed, f"inspect send-{seq}-* for unconfirmed recipients: {failed}")
    return seq


def measure(path, imports=()):
    import usage
    doc = snapshot(path)
    local, rows, expected = [], {}, {}
    for alias, m in doc["members"].items():
        if not m.get("dispatch"):
            continue
        minimal = dict(runId=m.get("executionRun", doc["run"]), homeRunId=doc["run"],
                       taskId=m["task"], dispatchId=m["dispatch"],
                       agent=m["agent"], model=m["model"] or m.get("effectiveModel"), worktreeId=m["workspace"])
        if m["host"] == "local":
            local.append(minimal)
        else:
            expected[m["dispatch"]] = minimal
            rows[m["dispatch"]] = usage.result(minimal, reason="awaiting execution host report")
            atomic(path / (alias + ".request.json"), json.dumps(minimal))
    rows.update(usage.report(local, follow_ups=True)["dispatches"])
    seen = set()
    for source in imports:
        for key, row in json.loads(source.read_text(encoding="utf-8"))["dispatches"].items():
            row = usage.remote_row(key, row)
            root = row["rootDispatchId"]
            require(root in expected and key not in seen and (key not in rows or key == root),
                    "duplicate or unexpected remote dispatch")
            wanted = expected[root]
            require(all(wanted[k] == row[k] for k in ("runId", "agent", "model"))
                    and (root != key or wanted["taskId"] == row["taskId"]), "remote receipt mismatch")
            seen.add(key)
            rows[key] = row
    report = usage.summarize(rows)
    chains = {}
    for entry in rows.values():
        chains.setdefault(entry["rootDispatchId"], []).append(entry)
    with edit(path, wake=False) as fresh:
        require(fresh["members"] == doc["members"], "board changed, measure again")
        for m in fresh["members"].values():
            stats = report["agents"].get(m.get("dispatch"), {})
            row = rows.get(m.get("dispatch"), {})
            m.pop("providerEvidence", None)
            if (row.get("status") == "measured" and m["model"] is not None
                    and row["agent"] == m["agent"] and row["model"] == m["model"]
                    and m["agent"] in usage.SOURCES and row.get("source") == usage.SOURCES[m["agent"]]):
                proof = {"model": row["model"]}
                if m["effort"] is not None and row.get("verifiedEffort"):
                    proof["effort"] = row["verifiedEffort"]
                m["providerEvidence"] = proof
            # A follow-up cannot undo a contradiction, nor supply missing proof for the root.
            for entry in chains.get(m.get("dispatch"), []):
                if m.get("providerConflict"):
                    break
                conflict = entry.get("conflict")
                actual = entry.get("verifiedEffort")
                if actual and m["effort"] is not None and actual != m["effort"]:
                    conflict = "effort"
                if not conflict or m.get(conflict) is None:
                    continue
                m["providerConflict"] = {"field": conflict}
                if conflict == "effort" and actual:
                    m["providerConflict"]["effort"] = actual
                if m["state"] == "done":
                    m.update(state="unverified", updated=time.time(), epoch=m.get("epoch", 0) + 1)
                event(fresh, "chair", "conflict", m["dispatch"] + " · provider " + conflict + " mismatch", to="chair")
            m.update(totalTokens=stats.get("totalTokens"), usage=stats.get("status", "unknown"))
        atomic(path / "usage.json", json.dumps(report, indent=2))
        event(fresh, "chair", "usage", json.dumps(report["total"]))
    return report["total"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("init")
    create.add_argument("--run", required=True)
    create.add_argument("--timeout", type=int, default=900)
    show = commands.add_parser("show").add_mutually_exclusive_group()
    show.add_argument("--json", action="store_true")
    show.add_argument("--shared", action="store_true")
    commands.add_parser("close")
    settle = commands.add_parser("confirm-no-start", help="only after positively proving no launch occurred")
    settle.add_argument("name")
    settle.add_argument("--proof", required=True)
    settle.add_argument("--incomplete-receipt", action="store_true",
                        help="only after separately proving no start when a receipt was cut short")
    drop = commands.add_parser("withdraw", help="explicitly remove deferred work with the reason recorded")
    drop.add_argument("name")
    drop.add_argument("--note", required=True)
    recover = commands.add_parser("reconcile")
    recover.add_argument("name")
    recover.add_argument("--request", help="recover a completed Orca mutation receipt by request ID")
    commands.add_parser("usage").add_argument("--include", type=Path, action="append", default=[])
    change = commands.add_parser("state")
    change.add_argument("name")
    change.add_argument("status", choices=["active", "blocked", "done", "failed", "unverified"])
    change.add_argument("--note", required=True)
    change.add_argument("--waiting", nargs="*", default=[])
    change.add_argument("--stop-reason")
    change.add_argument("--dispatch", required=True)
    write = commands.add_parser("post")
    write.add_argument("--by", default="chair")
    write.add_argument("--dispatch")
    write.add_argument("--file", type=Path, required=True)
    write.add_argument("--to")
    write.add_argument("--reply")
    write.add_argument("--key")
    args = parser.parse_args()
    p = args.directory.absolute()
    if args.action == "init":
        init(p, args.run, args.timeout)
    elif args.action == "show":
        doc = snapshot(p)
        print(json.dumps(doc) if args.json else render(doc, shared=args.shared))
    elif args.action == "post":
        print(post(p, args.by, args.file.read_text(encoding="utf-8"), args.to, args.key, args.dispatch, args.reply))
    elif args.action == "state":
        state(p, args.name, args.status, args.note, args.waiting, args.stop_reason, args.dispatch)
    elif args.action == "reconcile":
        reconcile(p, args.name, args.request)
    elif args.action == "confirm-no-start":
        resolve_absent(p, args.name, args.proof, args.incomplete_receipt)
    elif args.action == "usage":
        print(json.dumps(measure(p, args.include)))
    elif args.action == "withdraw":
        with edit(p) as doc:
            require(args.name in doc.get("deferred", []), "not deferred")
            doc["deferred"].remove(args.name)
            doc.get("deferredAgents", {}).pop(args.name, None)
            event(doc, "chair", "withdrawn", args.name + " · " + args.note)
    elif args.action == "close":
        with edit(p) as doc:
            require(not doc.get("deferred"), "deferred tasks remain")
            require(all(m["state"] in FINAL for m in doc["members"].values()), "unsettled members")
            doc["closed"] = True
            event(doc, "chair", "closed", "Run archived locally")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    os.umask(0o077)
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as exc:
        sys.exit("STOP: " + str(exc))
