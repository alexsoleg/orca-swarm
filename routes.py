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

from allocation import allocate

ROLES = ("code", "plan", "review", "read", "fable")
DEFAULTS = json.loads(Path(__file__).with_name("codex-claude.json").read_text(encoding="utf-8"))
MAX_AGE = 15 * 60
RESERVE = 20
COORDINATOR_EXTRA = 10
CLAUDE_CLIENTS = ("claude", "claude-agent-teams")
PROVIDERS = tuple(DEFAULTS["agents"])  # v1 compatibility, never the active allowlist


class OrcaError(ValueError):
    """Orca failed. `code` is the CLI's machine-readable error code, if it gave one."""
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code if isinstance(code, str) else None


def orca(*args):
    exe = os.environ.get("ORCA_CLI_COMMAND") or ("orca-dev" if os.environ.get("ORCA_DEV_REPO_ROOT")
          else "orca-ide" if sys.platform.startswith("linux") else "orca")
    code = None
    try:
        proc = subprocess.run([exe, *args, "--json"], text=True, encoding="utf-8", capture_output=True, timeout=40)
        data = json.loads(proc.stdout)
        if proc.returncode or data.get("ok") is not True:
            error = data.get("error")
            code = error.get("code") if isinstance(error, dict) else None
            raise ValueError
        return data["result"]
    except (OSError, ValueError, KeyError, AttributeError, subprocess.TimeoutExpired) as exc:
        # Never echo the account response or stderr (may include unrelated account data).
        raise OrcaError("Orca unavailable or invalid response: " + " ".join(args[:2]), code) from exc


def latest(catalog, agent, family, effort):
    rx = (rf"gpt-(\d+)(?:\.(\d+))?-{family}" if agent == "codex" else
          rf"claude-{family}-(\d+)(?:-(\d+))?")
    found = []
    for model in catalog:
        match = re.fullmatch(rx, model.get("id", ""))
        if match and all(len(v or "") <= 3 for v in match.groups()) and not model.get("disabled") and not model.get("hidden"):
            found.append((tuple(int(x or 0) for x in match.groups()), model))
    if not found:
        raise ValueError("missing " + family)
    _, model = max(found, key=lambda x: x[0])
    if effort and not any(x.get("value") == effort for x in model.get("efforts", [])):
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
            "reserve": reserve, "ageSeconds": max(0, age),
            "session": "observed" if "session" in keys else "unknown"}


def fields(obj, allowed):
    if not isinstance(obj, dict) or set(obj).difference(allowed):
        raise ValueError("invalid or unknown configuration fields")
    return obj


def integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError("expected integer >= " + str(minimum))
    return value


def agent_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", value):
        raise ValueError("invalid agent ID")
    return value


def selector(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 256 or value.startswith("-")
            or not value.isprintable() or any(c.isspace() for c in value)):
        raise ValueError("invalid model or effort ID")
    return value


def profiles(raw):
    if not isinstance(raw, dict) or not raw:
        raise ValueError("provide a nonempty agents map")
    for agent, profile in raw.items():
        agent_id(agent)
        fields(profile, ("roles", "quota"))
        mode = profile.get("quota")
        if mode not in ("metered", "slots") or (agent in ("codex", "claude") and mode != "metered"):
            raise ValueError("choose a quota policy; Codex and Claude require metered")
        roles = fields(profile.get("roles"), ROLES)
        if not roles:
            raise ValueError("every configured agent needs at least one role")
        for role, spec in roles.items():
            fields(spec, ("model", "family", "effort"))
            for v in spec.values():
                selector(v)
            if "family" in spec:
                if ("model" in spec or agent not in ("codex", "claude")
                        or not re.fullmatch("[a-z][a-z0-9]*", spec["family"])):
                    raise ValueError("use one native family or one exact model ID")
            if "effort" in spec and not ({"model", "family"} & spec.keys()):
                raise ValueError("effort requires a model or family")
            if role == "fable" or spec.get("family") == "fable" or "fable" in spec.get("model", "").lower():
                if role != "fable" or spec.get("family") != "fable":
                    raise ValueError("reserve the fable role for the Fable family")
            if role == "fable" and agent != "claude":
                raise ValueError("the fable role requires Claude")
    return raw


def load_config(path):
    if path is None:
        path = Path.home() / ".config/orca-swarm/config.json"
        if not path.exists() and not path.is_symlink():
            return settings({})
    return settings(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields))


def assignments(values, tasks, allowed):
    pins = {}
    for value in values:
        name, sep, agent = value.partition("=")
        if not sep or name not in tasks or name in pins or agent not in allowed:
            raise ValueError("each --assign needs one listed task and an eligible configured agent")
        pins[name] = agent
    return pins


def model_for(catalog, agent, spec):
    effort = spec.get("effort")
    if "family" in spec:
        return latest(catalog, agent, spec["family"], effort), effort
    if "model" not in spec:
        return None, None  # Orca uses the enabled worker's own default.
    found = [m for m in catalog if m.get("id") == spec["model"]
             and not m.get("hidden") and not m.get("disabled")]
    if len(found) != 1:
        raise ValueError("unavailable or ambiguous model ID")
    if effort and not any(e.get("value") == effort for e in found[0].get("efforts", [])):
        raise ValueError("unavailable effort level")
    return spec["model"], effort


def settings(raw):
    """An explicit host map replaces, rather than extends, the local default."""
    fields(raw, ("version", "maxWorkers", "marginPerWorker", "perProvider", "hosts", "agents"))
    if integer(raw.get("version", 1)) != 1:
        raise ValueError("unsupported configuration version")
    maximum = integer(raw.get("maxWorkers", DEFAULTS["maxWorkers"]), 1)
    step = integer(raw.get("marginPerWorker", DEFAULTS["marginPerWorker"]), 1)
    if step > 100:
        raise ValueError("marginPerWorker cannot exceed 100 percentage points")
    agents = profiles(raw.get("agents", DEFAULTS["agents"]))
    caps = fields(raw.get("perProvider", {}), agents)
    caps = {p: integer(caps.get(p, 1 if spec["quota"] == "slots" else DEFAULTS["perProvider"].get(p, 3)))
            for p, spec in agents.items()}
    hosts = raw.get("hosts", {"local": {}})
    if not isinstance(hosts, dict) or not hosts:
        raise ValueError("expected an explicit, nonempty host map")
    policies = {}
    for host, policy in hosts.items():
        if not isinstance(host, str) or not host.strip() or host != host.strip():
            raise ValueError("expected local or exact paired environment ID")
        fields(policy, ("maxWorkers", "providers", "active"))
        # Explicit providers on a paired machine assert shared local accounts.
        allowed = policy.get("providers", list(agents) if host == "local" else None)
        if (not isinstance(allowed, list) or not allowed or any(p not in agents for p in allowed)
                or len(set(allowed)) != len(allowed)):
            raise ValueError("specify authorized providers on every remote host")
        active = fields(policy.get("active", {}), agents)
        policies[host] = dict(maxWorkers=integer(policy.get("maxWorkers", maximum)),
                              providers=allowed, active={p: integer(n) for p, n in active.items()})
    return dict(agents=agents, maxWorkers=maximum, marginPerWorker=step, perProvider=caps, hosts=policies)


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


def discover(config, project, providers, only=None, role=None):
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
            installed = {item["id"] for item in installed if not item.get("disabled") and item.get("enabled") is not False}
        except (ValueError, KeyError, AttributeError, TypeError) as exc:
            skipped[host] = str(exc) if isinstance(exc, ValueError) else "invalid host data"
            continue
        catalogs = {}
        for agent in eligible:
            if agent not in installed:
                skipped[host + "/" + agent] = "agent not installed or disabled"
                continue
            if role and not config["agents"][agent]["roles"][role]:
                catalogs[agent] = []  # Use native defaults even if model discovery is unsupported.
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
        agent_id(member["agent"])
        if (member["state"] not in ("pending", "active", "blocked", "uncertain")
                or not member["host"]):
            raise ValueError("invalid outstanding board member")
        by_provider[member["agent"]] += 1
        by_host[member["host"]] += 1
    return by_provider, by_host


def wave_size(count, tasks):
    # Task IDs become spec and job paths, including on case-insensitive volumes.
    if (len({t.casefold() for t in tasks}) != len(tasks)
            or any(not re.fullmatch(r"\w[\w.-]{0,79}", t) or ".." in t or t.endswith((".", ".lock"))
                   for t in tasks)):
        raise ValueError("--tasks must be distinct short identifiers")
    return (len(tasks) or 1) if count is None else integer(count, 1)


def select(role, count, coordinator, limits, catalogs, now, claude_isolated=False, busy=(),
           *, tasks=(), config=None, members=None, project=None, targets=None, skipped=None, pinned=None):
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
    profiles = config["agents"]
    eligible = [p for p, profile in profiles.items() if role in profile["roles"] and p not in busy]
    pinned = pinned or {}
    if any(t not in tasks or p not in eligible for t, p in pinned.items()):
        raise ValueError("invalid task assignment")
    step = config["marginPerWorker"]
    budgets, info = {}, {}
    for agent in eligible:
        try:
            if agent in CLAUDE_CLIENTS and not claude_isolated:
                raise ValueError("advisor suppression not confirmed")
            budget = config["perProvider"][agent]
            if profiles[agent]["quota"] == "metered":
                data = capacity(limits.get(agent) or {}, agent, role, coordinator, now)
                budget = min(budget, int(data["margin"] // step))
            else:
                # A slot is a concurrency limit. Never turn it into a quota estimate.
                data = dict(margin=None, weeklyMargin=None, reserve=None, ageSeconds=0, session="unknown")
            budget -= active[agent]
            if budget <= 0:
                raise ValueError("agent cap or quota margin exhausted")
            info[agent], budgets[agent] = data, budget
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            skipped[agent] = str(exc) if isinstance(exc, ValueError) else "malformed provider data"

    cap = min(config["maxWorkers"], ceiling) if ceiling is not None else config["maxWorkers"]
    remaining = min(count, max(0, cap - sum(active.values())), sum(budgets.values()))
    candidates, free = {}, {}
    for host in sorted(targets, key=lambda h: (h != "local", load[h])):
        policy = config["hosts"][host]
        free[host] = policy["maxWorkers"] - load[host]
        if free[host] <= 0:
            skipped[host] = "host at capacity"
            continue
        repo, models = targets[host]
        options = {}
        for agent in budgets:
            if agent not in policy["providers"]:
                continue
            try:
                if agent not in models:
                    raise ValueError("agent unavailable on host")
                model, effort = model_for(models[agent], agent, profiles[agent]["roles"][role])
                source = "local" if host == "local" else "local-shared"
                options[agent] = dict(info[agent], agent=agent, model=model, effort=effort,
                                      host=host, repoId=repo,
                                      quotaSource=source if info[agent]["margin"] is not None else "slots")
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                skipped[host + "/" + agent] = str(exc) if isinstance(exc, ValueError) else "invalid catalog"
        if options:
            candidates[host] = options

    # Compare only viable metered agents with native readers. Other agents have no comparable counts.
    measured = {p for opts in candidates.values() for p in opts
                if profiles[p]["quota"] == "metered" and p in ("codex", "claude")}
    observed = {p: [m["totalTokens"] for m in (members or {}).values()
                    if m.get("agent") == p and m.get("role") == role
                    and m.get("state") == "done" and m.get("usage") == "measured"
                    and type(m.get("totalTokens")) is int] for p in measured}
    compare = len(observed) >= 2 and all(observed.values())
    tie = {p: sum(v) for p, v in observed.items()} if compare else {}

    def rank(agent, assigned):
        used = active[agent] + assigned
        margin = info[agent]["margin"]
        return (margin is not None, margin - step * used if margin is not None else -used,
                -used, agent in tie, -tie.get(agent, 0), agent != coordinator)

    ordered = tasks or list(range(min(count, remaining)))
    matches = allocate(ordered, pinned, candidates, free, budgets, rank, role == "code", remaining)
    workers = []
    for slot, (task, agent, host) in enumerate(matches, 1):
        worker = dict(candidates[host][agent], slot=slot)
        if tasks:
            worker["task"] = task
        workers.append(worker)
    admitted = {t for t, _, _ in matches}
    return dict(role=role, requested=requested, workers=workers, skipped=skipped, projectId=project,
                assignments=dict(pinned),
                measuredTieBreak=tie if compare else None, deferred=requested - len(workers),
                deferredTasks=[t for t in tasks if t not in admitted], checkedAt=now)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=ROLES)
    parser.add_argument("--count", type=int, help="concurrency ceiling, including outstanding reservations")
    parser.add_argument("--tasks", nargs="+", default=[], help="distinct independent task IDs in priority order")
    parser.add_argument("--config", type=Path, help="JSON limits and authorized hosts")
    parser.add_argument("--board", type=Path, help="private run directory for current outstanding work")
    parser.add_argument("--project", help="exact Orca project ID, required for paired hosts")
    parser.add_argument("--coordinator", type=agent_id, required=True)
    parser.add_argument("--busy", type=agent_id, action="append", default=[])
    parser.add_argument("--host", help="restrict to this exact authorized host ID")
    parser.add_argument("--agent", type=agent_id, help="restrict to this provider")
    parser.add_argument("--assign", action="append", default=[], metavar="TASK=AGENT",
                        help="pin a listed task to a configured agent (repeatable)")
    parser.add_argument("--claude-isolated", action="store_true",
                        help="only after verifying advisor suppression on the target launch path")
    args = parser.parse_args()
    wave_size(args.count, args.tasks)
    config = load_config(args.config)
    configured = config["agents"]
    if any(p not in configured for p in args.busy):
        raise ValueError("unknown --busy agent")
    if args.agent:
        if args.agent not in configured or args.role not in configured[args.agent]["roles"]:
            raise ValueError("agent not configured for this role")
        args.busy.extend(p for p in configured if p != args.agent)
    eligible = [p for p, a in configured.items() if args.role in a["roles"] and p not in args.busy]
    pinned = assignments(args.assign, args.tasks, eligible)
    providers = [p for p in eligible if p not in CLAUDE_CLIENTS or args.claude_isolated]
    targets, skipped = discover(config, args.project, providers, args.host, args.role)
    limits = {}
    if any(configured[p]["quota"] == "metered" for p in providers):
        try:
            limits = orca("account", "list")["rateLimits"]
            if not isinstance(limits, dict):
                limits = {}
        except (ValueError, KeyError, TypeError) as exc:
            # Metered agents fail closed. Explicitly slot-limited workers remain independent.
            limits = {}
            if getattr(exc, "code", None) == "accounts_managed_by_desktop":
                # On WSL the Windows desktop app owns the accounts, so ask it for confirmed readings.
                import wsl_quota
                limits = wsl_quota.limits([p for p in providers if configured[p]["quota"] == "metered"])
    members = {}
    if args.board:
        import board
        snapshot = board.snapshot(args.board)
        if args.count is None:
            args.count = snapshot.get("ceiling")
        members = snapshot["members"]
        for task in args.tasks:
            if task in snapshot.get("deferredAgents", {}):
                pinned.setdefault(task, snapshot["deferredAgents"][task])
        if snapshot.get("closed") or not isinstance(members, dict):
            raise ValueError("closed or invalid board")
    route = select(args.role, args.count, args.coordinator, limits, {}, time.time(),
                   args.claude_isolated, args.busy, tasks=args.tasks, config=config, members=members,
                   project=args.project, targets=targets, skipped=skipped, pinned=pinned)
    if any(not w["repoId"] for w in route["workers"]):
        route["warning"] = "Unverified local repository. Supply --project before launching."
    print(json.dumps(route, indent=2))
    return 0 if route["workers"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        sys.exit(str(exc) if isinstance(exc, ValueError) else "Invalid configuration, board or Orca data")
