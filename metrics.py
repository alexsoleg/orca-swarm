#!/usr/bin/env python3
"""Opt-in local observations for Pieces. No session text or session identifiers."""
import argparse
import fcntl
import json
import os
from pathlib import Path
from statistics import median
import sys
import time
import uuid

import board
import usage
from verify import require


def number(raw):
    n = int(raw)
    if n < 0:
        raise argparse.ArgumentTypeError("expected a nonnegative count")
    return n


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("enable", "disable", "status", "report"):
        sub.add_parser(name)
    start = sub.add_parser("start")
    start.add_argument("--kind", choices=("text", "review", "calculation", "analysis"), required=True)
    start.add_argument("--shape", choices=("parallel", "sequential", "mixed"), required=True)
    start.add_argument("--scope", choices=("standalone", "study"), default="standalone")
    start.add_argument("--mode", choices=("pieces", "direct"), default="pieces")
    start.add_argument("--pair", help="'new' or the first run ID, only for an approved comparison")
    sub.add_parser("candidate").add_argument("id")
    finish = sub.add_parser("finish")
    finish.add_argument("id")
    finish.add_argument("--outcome", choices=("accepted", "failed", "stopped"), required=True)
    for field in ("reworks", "issues", "dispatches"):
        finish.add_argument("--" + field, type=number, required=True)
    finish.add_argument("--usage", action="append", type=Path, default=[])
    total = sub.add_parser("total", help="attest a complete, single-meter count including the chair")
    total.add_argument("id")
    total.add_argument("--meter", required=True, choices=("codex", "claude"))
    total.add_argument("--tokens", type=number, required=True)
    sub.add_parser("match", help="attest identical conditions and equivalent checked quality").add_argument("id")
    return parser.parse_args(argv)


def workers(files, expected):
    dispatches = {}
    for path in files:
        doc = json.loads(path.read_text(encoding="utf-8"))
        for key, raw in doc["dispatches"].items():
            clean = usage.remote_row(key, raw)
            require(dispatches.setdefault(key, clean) == clean, "conflicting counters")
    require(len(dispatches) <= expected, "account for every dispatch, including follow-ups")
    counts = usage.aggregate(dispatches.values())
    if counts["status"] == "measured" and len(dispatches) < expected:
        counts["status"] = "partial"
    providers = {d["agent"] for d in dispatches.values()}
    subtotals = {}
    for d in dispatches.values():
        if d["totalTokens"] is not None:
            meter = d["agent"]
            subtotals[meter] = subtotals.get(meter, 0) + d["totalTokens"]
    return dict(expected=expected, observed=counts["observedCount"], coverage=counts["status"],
                workerTokens=subtotals,
                workerMeter=next(iter(providers)) if len(providers) == 1 and providers <= set(usage.SOURCES)
                else ("mixed" if providers else None))


def group(row):
    return row["scope"], row["kind"], row["shape"]


def middle(values):
    data = [v for v in values if v is not None]
    return round(median(data), 3) if data else None


def report(rows):
    groups, pairs = {}, {}
    for row in rows.values():
        groups.setdefault(group(row) + (row["mode"],), []).append(row)
        if row["pair"]:
            pairs.setdefault(group(row), {}).setdefault(row["pair"], {})[row["mode"]] = row
    result = {"runs": len(rows), "groups": [], "comparisons": []}
    for (scope, kind, shape, mode), runs in sorted(groups.items()):
        closed = [r for r in runs if "outcome" in r]
        accepted = [r for r in closed if r["outcome"] == "accepted"]
        reviewed = [r for r in accepted if "candidate" in r]
        result["groups"].append(dict(
            scope=scope, kind=kind, shape=shape, mode=mode, runs=len(runs), open=len(runs)-len(closed),
            accepted=len(accepted), failed=sum(r["outcome"] == "failed" for r in closed),
            stopped=sum(r["outcome"] == "stopped" for r in closed),
            acceptedMedianSeconds=middle(r["seconds"] for r in accepted),
            timedReviews=len(reviewed),
            reviewAndFixMedianSeconds=middle(r["seconds"]-r["candidate"] for r in reviewed),
            issues=sum(r["issues"] for r in closed), reworks=sum(r["reworks"] for r in closed),
            observedDispatches=sum(r["observed"] for r in closed),
            expectedDispatches=sum(r["expected"] for r in closed),
            observedWorkerTokens={m: sum(r["workerTokens"].get(m, 0) for r in closed)
                                  for m in usage.SOURCES if any(m in r["workerTokens"] for r in closed)},
            coverage={s: sum(r["coverage"] == s for r in closed) for s in ("measured", "partial", "unknown")}))
    for (scope, kind, shape), trials in sorted(pairs.items()):
        times, tokens = [], []
        for key, trial in trials.items():
            if not rows[key].get("matched"):
                continue
            p, d = trial["pieces"], trial["direct"]
            times.append(100 * (1 - p["seconds"] / d["seconds"]))
            if p.get("meter") and p["meter"] == d.get("meter"):
                tokens.append(100 * (1 - p["tokens"] / d["tokens"]))
        result["comparisons"].append(dict(
            scope=scope, kind=kind, shape=shape, pairsStarted=len(trials),
            comparablePairs=len(times), excludedOrPending=len(trials)-len(times),
            medianTimeSavedPct=middle(times), comparableTokenPairs=len(tokens),
            medianTokensSavedPct=middle(tokens)))
    return result


def update(rows, args, now):
    if args.action == "start":
        key = uuid.uuid4().hex
        row = dict(started=now, kind=args.kind, shape=args.shape, scope=args.scope,
                   mode=args.mode, pair=key if args.pair == "new" else args.pair)
        if args.pair is not None and args.pair != "new":
            first = rows.get(args.pair)
            require(first and first["pair"] == args.pair and first.get("outcome")
                    and first["started"] + first["seconds"] <= now + 0.001
                    and group(first) == group(row) and first["mode"] != args.mode
                    and sum(r["pair"] == args.pair for r in rows.values()) == 1, "invalid pair")
        rows[key] = row
        return key
    row = rows.get(args.id)
    require(row, "unknown run")
    if args.action == "match":
        pair = [r for r in rows.values() if r["pair"] == args.id]
        require(len(pair) == 2 and all(r.get("outcome") == "accepted" and r["seconds"] > 0
                                      for r in pair), "two accepted timed runs required")
        row["matched"] = True
    elif args.action == "total":
        require("outcome" in row and "tokens" not in row and args.tokens > 0
                and args.tokens >= row["workerTokens"].get(args.meter, 0)
                and (not row["expected"] or row["workerMeter"] == args.meter
                     and row["coverage"] == "measured"), "incompatible or duplicate interval total")
        row.update(tokens=args.tokens, meter=args.meter)
    else:
        elapsed = round(now - row["started"], 3)
        require("outcome" not in row and elapsed >= row.get("candidate", 0), "closed run or clock change")
        if args.action == "candidate":
            require("candidate" not in row, "first candidate already recorded")
            row["candidate"] = elapsed
        else:
            row.update(seconds=elapsed, outcome=args.outcome, issues=args.issues, reworks=args.reworks,
                       **workers(args.usage, args.dispatches))
    return "recorded"


def run(argv=None):
    args = arguments(argv)
    root = Path.home() / ".local/state/orca-swarm/pieces-metrics"
    path = root / "runs.json"
    if args.action != "enable" and not root.exists():
        return report({}) if args.action == "report" else "disabled"
    require(not any((p / ".git").exists() for p in (root.resolve(), *root.resolve().parents)),
            "refusing to keep metrics inside a Git worktree")
    if args.action == "enable":
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    board.private(root)

    def snapshot():
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(enabled=False, runs={})

    # Writers replace the whole file atomically. Readers need no writable lock.
    if args.action in ("status", "report"):
        doc = snapshot()
        if args.action == "report":
            return report(doc["runs"])
        return "enabled" if doc["enabled"] else "disabled"

    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = snapshot()
        if args.action in ("enable", "disable"):
            doc["enabled"] = args.action == "enable"
            result = "enabled" if doc["enabled"] else "disabled"
        elif not doc["enabled"]:
            return "disabled"
        else:
            result = update(doc["runs"], args, time.time())
        board.atomic(path, json.dumps(doc, sort_keys=True) + "\n")
        return result


if __name__ == "__main__":
    os.umask(0o077)
    try:
        answer = run()
        print(json.dumps(answer, indent=2) if isinstance(answer, dict) else answer)
    except (ValueError, KeyError, TypeError, OSError, AttributeError, OverflowError) as error:
        sys.exit("Metrics not recorded. Check private storage, run state, counts and usage reports. "
                 + (str(error) if type(error) is ValueError else ""))
