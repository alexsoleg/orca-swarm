"""Quota readings for a WSL chair whose accounts are managed by the Windows Orca desktop app.

Read only. A reading is used only when the agent signed in here is the same account that
the desktop measured. Anything unconfirmed is omitted, so the planner still fails closed.
Never prints or stores account data.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading

CMD = "/mnt/c/Windows/System32/cmd.exe"
CLI = "Programs/orca/resources/bin/orca.exe"
FAILURES = (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError)


def output(*cmd, cwd=None, timeout=25):
    return subprocess.run(cmd, cwd=cwd, timeout=timeout, check=True, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode("utf-8", "replace")


def desktop_accounts():
    """Ask the Orca of the current Windows user, never another profile's."""
    folder = output(CMD, "/d", "/c", "echo %LOCALAPPDATA%", cwd="/mnt/c").strip()
    base = output("wslpath", "-u", folder).strip()
    data = json.loads(output(str(Path(base) / CLI), "account", "list", "--json", cwd="/mnt/c", timeout=40))
    if data.get("ok") is not True:
        raise ValueError("desktop Orca unavailable")
    return data["result"]


def claude_identity():
    row = json.loads(output("claude", "auth", "status", "--json"))
    return (row["email"], row["orgId"]) if row["loggedIn"] is True else None


def kill_group(proc):
    """Stop the probe and its children. A launcher's child would keep the pipe open."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass  # Already gone.


def codex_identity(timeout=25):
    with subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, encoding="utf-8", start_new_session=True) as proc:
        timer = threading.Timer(timeout, kill_group, [proc])
        timer.start()
        try:
            def ask(number, method, params):
                proc.stdin.write(json.dumps(dict(id=number, method=method, params=params)) + "\n")
                proc.stdin.flush()
                for line in proc.stdout:
                    message = json.loads(line)
                    if message.get("id") == number:
                        return message["result"]
                raise ValueError("no Codex answer")
            ask(1, "initialize", dict(clientInfo=dict(name="orca-swarm", version="1")))
            proc.stdin.write(json.dumps(dict(method="initialized")) + "\n")
            row = ask(2, "account/read", {})
            return row["account"]["email"], row["workspaceRouting"]["chatgptAccountId"]
        finally:
            timer.cancel()
            kill_group(proc)


def antigravity_identity():
    """Address reported by `agy login --status`. agy's credential files are never opened."""
    match = re.fullmatch(r"Signed in as (\S+@\S+) \(Google OAuth\)\.\s*", output("agy", "login", "--status"))
    return (match.group(1),) if match else None  # Signed out (exit 1) raises; unknown text fails closed.


def measured_identity(agent, data):
    """Identity behind the desktop reading, or None if it cannot be established."""
    meta = data["rateLimits"][agent]["usageMetadata"]
    reading = meta["readingAccount"]
    if reading["runtime"] != "host" or reading["wslDistro"] is not None:
        return None
    if agent == "antigravity":
        account = meta["account"]
        known = isinstance(account["id"], str) and account["id"].strip()
        return (account["email"],) if known and account["id"] == reading["accountId"] else None
    group = data[agent]
    if reading["accountId"] is not None or group["activeAccountId"] is not None:
        return None  # An Orca-managed account, not the Windows sign-in compared below.
    if agent == "claude":
        return group["systemDefaultEmail"], group["systemDefaultOrganizationUuid"]
    return group["systemDefault"]["email"], group["systemDefault"]["providerAccountId"]


IDENTITIES = dict(claude=claude_identity, codex=codex_identity, antigravity=antigravity_identity)


def same(left, right):
    """Compare (email, *ids). Only the email ignores case."""
    return (bool(left) and bool(right) and len(left) == len(right)
            and all(isinstance(x, str) and x.strip() for x in (*left, *right))
            and left[0].strip().casefold() == right[0].strip().casefold()
            and [x.strip() for x in left[1:]] == [x.strip() for x in right[1:]])


def attempt(function, *args):
    try:
        return function(*args)
    except FAILURES:
        return None


def limits(agents):
    """Desktop rows for the agents whose account here is confirmed to be the measured one."""
    agents = [a for a in agents if a in IDENTITIES]
    if not agents or not os.environ.get("WSL_DISTRO_NAME"):
        return {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        desktop = pool.submit(attempt, desktop_accounts)
        here = {a: pool.submit(attempt, IDENTITIES[a]) for a in agents}
        data = desktop.result()
        if not isinstance(data, dict):
            return {}
        return {a: data["rateLimits"][a] for a in agents
                if same(attempt(measured_identity, a, data), here[a].result())}
