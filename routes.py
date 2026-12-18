#!/usr/bin/env python3
"""Plan one Orca wave. Never launch workers, switch accounts or persist usage."""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

# Codex and Claude Code model IDs are deliberately constrained to approved families.
ROLES = {
    "code": {"codex": "sol", "claude": "sonnet"},
    "plan": {"codex": "astra", "claude": "opus"},
    "review": {"codex": "astra", "claude": "opus"},
    "read": {"claude": "haiku"},
    "fable": {"claude": "fable"},
}
EFFORT = {"code": "high", "plan": "xhigh", "review": "xhigh", "fable": "xhigh", "read": "medium"}
MAX_AGE = 15 * 60
RESERVE = 20
COORDINATOR_EXTRA = 10
PROVIDERS = ("codex", "claude")


def orca(*args):
    exe = os.environ.get("ORCA_CLI_COMMAND") or ("orca-dev" if os.environ.get("ORCA_DEV_REPO_ROOT")
          else "orca-ide" if sys.platform.startswith("linux") else "orca")
    try:
        proc = subprocess.run([exe, *args, "--json"], text=True, encoding="utf-8", capture_output=True, timeout=40)
        data = json.loads(proc.stdout)
        if proc.returncode or data.get("ok") is not True:
            raise ValueError
        return data["result"]
    except (OSError, ValueError, KeyError, AttributeError, subprocess.TimeoutExpired) as exc:
        # Never echo the account response or stderr (may include unrelated account data).
        raise ValueError("Orca unavailable or invalid response: " + " ".join(args[:2])) from exc


def latest(catalog, agent, family, effort):
    rx = (rf"gpt-(\d+)(?:\.(\d+))?-{family}" if agent == "codex" else
          rf"claude-{family}-(\d+)(?:-(\d+))?")
    found = []
    for model in catalog:
        match = re.fullmatch(rx, model.get("id", ""))
        if match and not model.get("disabled") and not model.get("hidden"):
            found.append((tuple(int(x or 0) for x in match.groups()), model))
    if not found:
        raise ValueError("missing " + family)
    _, model = max(found, key=lambda x: x[0])
    if not any(x.get("value") == effort for x in model.get("efforts", [])):
        raise ValueError("effort not confirmed on " + family)
    return model["id"]


def number(x):
    return type(x) in (float, int) and math.isfinite(x)


def capacity(row, agent, role, coordinator, now):
    if (row.get("provider") != agent or row.get("status") != "ok" or row.get("error")
            or not number(row.get("updatedAt")) or "session" not in row):
        raise ValueError("missing usage")
    age = now - row["updatedAt"] / 1000
    if not -30 <= age <= MAX_AGE:
        raise ValueError("stale usage")
    meta = row.get("usageMetadata") or {}
    if (meta.get("attemptedAccount") and meta.get("readingAccount")
            and meta["attemptedAccount"] != meta["readingAccount"]):
        raise ValueError("account mismatch")
    # Orca clears inactive session windows. They never add positive headroom.
    # A reported nonzero use still requires a valid reset and enough reserve.
    keys = ["weekly"]
    session = row["session"]
    idle = (agent == "claude" and isinstance(session, dict)
            and number(session.get("usedPercent")) and session["usedPercent"] == 0
            and "resetsAt" in session and session["resetsAt"] is None)
    if session is not None and not idle:
        keys.append("session")
    if row.get("monthly") is not None:
        keys.append("monthly")
    if role == "fable":
        keys.append("fableWeekly")
    reserve = RESERVE + (COORDINATOR_EXTRA if agent == coordinator else 0)
    margins = {}
    for key in keys:
        win = row.get(key) or {}
        used, reset = win.get("usedPercent"), win.get("resetsAt")
        if (not number(used) or not 0 <= used <= 100 or not number(reset) or reset <= now * 1000
                or (key in ("weekly", "fableWeekly") and win.get("windowMinutes") != 10080)):
            raise ValueError("missing, invalid or expired " + key)
        margins[key] = 100 - used - reserve
        if margins[key] <= 0:
            raise ValueError("reserve reached for " + key)
    return {"weeklyMargin": margins["weekly"], "margin": min(margins.values()),
            "reserve": reserve, "ageSeconds": max(0, int(age)),
            "session": "observed" if "session" in keys else "unknown"}


def fields(obj, allowed):
    if not isinstance(obj, dict) or set(obj).difference(allowed):
        raise ValueError("invalid or unknown configuration fields")
    return obj


def integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError("expected integer >= " + str(minimum))
    return value


def settings(raw):
    """An explicit host map replaces, rather than extends, the local default."""
    fields(raw, ("version", "maxWorkers", "marginPerWorker", "perProvider", "hosts"))
    if integer(raw.get("version", 1)) != 1:
        raise ValueError("unsupported configuration version")
    maximum = integer(raw.get("maxWorkers", 6), 1)
    step = integer(raw.get("marginPerWorker", 10), 1)
    if step > 100:
        raise ValueError("marginPerWorker cannot exceed 100 percentage points")
    caps = fields(raw.get("perProvider", {}), PROVIDERS)
    caps = {p: integer(caps.get(p, 3)) for p in PROVIDERS}
    hosts = raw.get("hosts", {"local": {}})
    if not isinstance(hosts, dict) or not hosts:
        raise ValueError("expected an explicit, nonempty host map")
    policies = {}
    for host, policy in hosts.items():
        if not isinstance(host, str) or not host.strip() or host != host.strip():
            raise ValueError("expected local or exact paired environment ID")
        fields(policy, ("maxWorkers", "providers", "active"))
        # Explicit providers on a paired machine assert shared local accounts.
        allowed = policy.get("providers", list(PROVIDERS) if host == "local" else None)
        if (not isinstance(allowed, list) or not allowed or any(p not in PROVIDERS for p in allowed)
                or len(set(allowed)) != len(allowed)):
            raise ValueError("specify authorized providers on every remote host")
        active = fields(policy.get("active", {}), PROVIDERS)
        policies[host] = dict(maxWorkers=integer(policy.get("maxWorkers", maximum)),
                              providers=allowed, active={p: integer(n) for p, n in active.items()})
    return dict(maxWorkers=maximum, marginPerWorker=step, perProvider=caps, hosts=policies)


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate configuration key")
    return result


def current_repo():
    # An unmanaged nested repository may resolve to an unrelated parent workspace.
    try:
        tree = orca("worktree", "current", "--environment", "local")["worktree"]
        root = subprocess.check_output(["git", "rev-parse", "--show-toplevel"],
                                       text=True, stderr=subprocess.DEVNULL, timeout=10).strip()
        if tree["hostId"] == "local" and Path(tree["path"]).resolve() == Path(root).resolve():
            return tree["repoId"]
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        pass
    return None


def project_repo(host, project):
    if not project and host == "local":
        return current_repo()
    rows = orca("project", "setups", "--project", project, "--environment", host)["setups"]
    matches = [r["repoId"] for r in rows if r.get("hostId") == "local"
               and r.get("projectId") == project and r.get("kind") == "git"
               and r.get("setupState") == "ready"]
    if len(matches) != 1 or not isinstance(matches[0], str) or not matches[0].strip():
        raise ValueError("expected one ready Git setup on the target machine")
    return matches[0]


def discover(config, project, providers, only=None):
    """Restrict probes to explicitly authorized environments, setups and agents."""
    policies = config["hosts"]
    if only is not None:
        if only not in policies:
            raise ValueError("requested host is not authorized by this config")
        policies = {only: policies[only]}
    paired, targets, skipped = Counter(), {}, {}
    if project is not None and not project.strip():
        raise ValueError("--project must identify an exact project")
    if set(policies) - {"local"}:
        if not project:
            raise ValueError("--project is required for paired hosts")
        try:
            rows = orca("host", "list")["hosts"]
            paired = Counter(h["id"] for h in rows if h["kind"] == "environment")
        except (ValueError, KeyError, TypeError):
            skipped["paired"] = "paired environments unavailable"
    for host, policy in policies.items():
        if host != "local" and paired[host] != 1:
            skipped[host] = "not a unique paired environment ID"
            continue
        eligible = [p for p in providers if p in policy["providers"] and config["perProvider"][p]]
        if not eligible or not policy["maxWorkers"]:
            skipped[host] = "no authorized capacity"
            continue
        try:
            repo = project_repo(host, project)
            installed = orca("agent", "installed", "--environment", host)["agents"]
            installed = {item["id"] for item in installed}
        except (ValueError, KeyError, AttributeError, TypeError) as exc:
            skipped[host] = str(exc) if isinstance(exc, ValueError) else "invalid host data"
            continue
        catalogs = {}
        for agent in eligible:
            if agent not in installed:
                continue
            try:
                result = orca("agent", "models", "--agent", agent, "--environment", host)
                if result.get("agent") == agent:
                    catalogs[agent] = result["models"]
            except (ValueError, KeyError, AttributeError, TypeError):
                continue
        targets[host] = (repo, catalogs)
    return targets, skipped


def workload(config, members):
    by_provider, by_host = Counter(), Counter()
    for host, policy in config["hosts"].items():
        by_host[host] = sum(policy["active"].values())
        by_provider.update(policy["active"])
    for member in members.values():
        if member["state"] in ("done", "failed", "unverified"):
            continue
        if (member["state"] not in ("pending", "active", "blocked", "uncertain")
                or member["agent"] not in PROVIDERS or not member["host"]):
            raise ValueError("invalid outstanding board member")
        by_provider[member["agent"]] += 1
        by_host[member["host"]] += 1
    return by_provider, by_host


def balance_authors(workers, slots, preferred):
    """Cover both providers in the first two pieces without shrinking the wave."""
    if len(workers) < 2 or len(preferred) < 2:
        return
    other = next(p for p in preferred if p != workers[0]["agent"])
    for i, worker in enumerate(workers):
        if worker["agent"] == other:
            workers[1], workers[i] = workers[i], workers[1]
            return
    # All selected authors use one provider. The unused provider has quota.
    # Use an already selected host if possible, otherwise its first free host.
    for i in [*range(1, len(slots)), 0]:
        if other in slots[i]:
            workers[i] = slots[i][other]
            if i > 1:
                workers[1], workers[i] = workers[i], workers[1]
            return
    workers[1] = preferred[other]


def wave_size(count, tasks):
    # Task IDs become spec and job paths, including on case-insensitive volumes.
    if (len({t.casefold() for t in tasks}) != len(tasks)
            or any(not re.fullmatch(r"\w[\w.-]{0,79}", t) or ".." in t or t.endswith((".", ".lock"))
                   for t in tasks)):
        raise ValueError("--tasks must be distinct short identifiers")
    return (len(tasks) or 1) if count is None else integer(count, 1)


def select(role, count, coordinator, limits, catalogs, now, claude_isolated=False, busy=(),
           *, tasks=(), config=None, members=None, project=None, targets=None, skipped=None):
    """Allocate shared quota once per provider, even across many execution hosts."""
    config = settings({}) if config is None else config
    tasks = list(tasks)
    ceiling = count
    count = wave_size(count, tasks)
    requested = len(tasks) or count
    count = min(requested, count)
    if role not in ("code", "read"):
        count = 1
    if targets is None:
        targets = {"local": (None, catalogs)}
    skipped = dict(skipped or {})
    active, load = workload(config, {} if members is None else members)
    # Break equal-margin ties with measured consumption for this role on this
    # board. Cached input is included. Never convert tokens into quota points.
    observed = {p: [m["totalTokens"] for m in (members or {}).values()
                    if m.get("agent") == p and m.get("role") == role
                    and m.get("state") == "done" and m.get("usage") == "measured"
                    and type(m.get("totalTokens")) is int] for p in PROVIDERS}
    tie = {p: sum(v) if all(observed.values()) else 0 for p, v in observed.items()}
    step = config["marginPerWorker"]
    budgets, info = {}, {}
    for agent in ROLES[role]:
        try:
            if agent in busy:
                raise ValueError("already working or excluded")
            if agent == "claude" and not claude_isolated:
                raise ValueError("advisor suppression not confirmed")
            data = capacity(limits.get(agent) or {}, agent, role, coordinator, now)
            budget = min(config["perProvider"][agent], int(data["margin"] // step)) - active[agent]
            if budget <= 0:
                raise ValueError("provider cap or quota margin exhausted")
            info[agent], budgets[agent] = data, budget
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            skipped[agent] = str(exc) if isinstance(exc, ValueError) else "malformed provider data"

    # With two providers, reserve single-provider slots before choosing providers
    # for flexible hosts. Filling local slots first cannot strand a remote-only task.
    cap = min(config["maxWorkers"], ceiling) if ceiling is not None else config["maxWorkers"]
    remaining = min(count, max(0, cap - sum(active.values())), sum(budgets.values()))
    slots, reserved, preferred = [], Counter(), {}
    for host in sorted(targets, key=lambda h: (h != "local", load[h])):
        if remaining <= 0 and (len(slots) < 2 or len(preferred) == len(budgets)):
            break
        policy = config["hosts"][host]
        free = policy["maxWorkers"] - load[host]
        if free <= 0:
            skipped[host] = "host at capacity"
            continue
        repo, models = targets[host]
        candidates = {}
        for agent in budgets:
            if agent not in policy["providers"]:
                continue
            try:
                model = latest(models.get(agent, []), agent, ROLES[role][agent], EFFORT[role])
                candidates[agent] = dict(info[agent], agent=agent, model=model, effort=EFFORT[role],
                                         host=host, repoId=repo,
                                         quotaSource="local" if host == "local" else "local-shared")
                preferred.setdefault(agent, candidates[agent])
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                skipped[host + "/" + agent] = str(exc) if isinstance(exc, ValueError) else "invalid catalog"
        if not candidates:
            continue
        free = min(free, remaining)
        if len(candidates) == 1:
            only = next(iter(candidates))
            free = min(free, budgets[only] - reserved[only])
            reserved[only] += free
        slots.extend([candidates] * free)
        remaining -= free

    workers = []
    for candidates in slots:
        if len(candidates) == 1:
            reserved[next(iter(candidates))] -= 1
        agent = max((p for p in candidates if budgets[p] > reserved[p]),
                    key=lambda p: (info[p]["margin"] - step * active[p], -active[p], -tie[p], p != coordinator))
        workers.append(candidates[agent])
        budgets[agent] -= 1
        active[agent] += 1

    if role == "code":
        balance_authors(workers, slots, preferred)
    for slot, worker in enumerate(workers, 1):
        workers[slot - 1] = dict(worker, slot=slot)
        if tasks:
            workers[slot - 1]["task"] = tasks[slot - 1]

    return dict(role=role, requested=requested, workers=workers, skipped=skipped, projectId=project,
                measuredTieBreak=tie if all(observed.values()) else None,
                deferred=requested - len(workers), deferredTasks=tasks[len(workers):], checkedAt=int(now))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("--count", type=int, help="concurrency ceiling, including outstanding reservations")
    parser.add_argument("--tasks", nargs="+", default=[], help="distinct independent task IDs in priority order")
    parser.add_argument("--config", type=Path, help="JSON limits and authorized hosts")
    parser.add_argument("--board", type=Path, help="private run directory for current outstanding work")
    parser.add_argument("--project", help="exact Orca project ID, required for paired hosts")
    parser.add_argument("--coordinator", choices=("codex", "claude", "antigravity"), required=True)
    parser.add_argument("--busy", choices=PROVIDERS, action="append", default=[])
    parser.add_argument("--host", help="restrict to this exact authorized host ID")
    parser.add_argument("--agent", choices=PROVIDERS, help="restrict to this provider")
    parser.add_argument("--claude-isolated", action="store_true",
                        help="only after verifying advisor suppression on the target launch path")
    args = parser.parse_args()
    wave_size(args.count, args.tasks)
    config = settings(json.loads(args.config.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
                      if args.config else {})
    if args.agent:
        args.busy.extend(p for p in PROVIDERS if p != args.agent)
    providers = [p for p in ROLES[args.role] if p not in args.busy and (p != "claude" or args.claude_isolated)]
    targets, skipped = discover(config, args.project, providers, args.host)
    # Orca account list is local only. Do not query or infer extra remote budgets.
    limits = orca("account", "list")["rateLimits"]
    members = {}
    if args.board:
        import board
        snapshot = board.snapshot(args.board)
        if args.count is None:
            args.count = snapshot.get("ceiling")
        members = snapshot["members"]
        if snapshot.get("closed") or not isinstance(members, dict):
            raise ValueError("closed or invalid board")
    route = select(args.role, args.count, args.coordinator, limits, {}, time.time(),
                   args.claude_isolated, args.busy, tasks=args.tasks, config=config, members=members,
                   project=args.project, targets=targets, skipped=skipped)
    if any(not w["repoId"] for w in route["workers"]):
        route["warning"] = "Unverified local repository. Supply --project before launching."
    print(json.dumps(route, indent=2))
    return 0 if route["workers"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        sys.exit(str(exc) if isinstance(exc, ValueError) else "Invalid configuration, board or Orca data")
