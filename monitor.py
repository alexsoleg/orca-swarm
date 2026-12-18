#!/usr/bin/env python3
"""Local board alarms. Wake only on a committed board event or the next deadline."""
import argparse
from contextlib import contextmanager
import errno
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import select
import stat
import subprocess
import sys
import time


def _cycles(active):
    # Transitive closure on a small swarm. Mutual reachability isolates each
    # cycle group without counting tasks that merely wait for the group.
    reach = {k: set(task["waits_for"]).intersection(active) for k, task in active.items()}
    for pivot in reach:
        for targets in reach.values():
            if pivot in targets:
                targets.update(reach[pivot])
    for key in sorted(reach):
        if key in reach[key]:
            group = sorted(k for k in reach[key] if key in reach[k])
            if key == group[0]:
                yield group


def diagnose(snapshot, now=None):
    """Return current incidents and the next absolute wake time in epoch seconds."""
    report = {"closed": snapshot["closed"], "alerts": [], "next": None}
    if report["closed"]:
        return report
    now = time.time() if now is None else now
    tasks = {task["id"]: task for task in snapshot["tasks"]}
    active = {k: t for k, t in tasks.items() if t["status"] in ("active", "blocked")
              and not t.get("stopReason")}

    def alert(kind, ids, message, incident=None):
        attempts = [(k, tasks[k]["dispatch"], tasks[k].get("epoch", 0)) for k in ids]
        identity = json.dumps([kind, attempts, incident], sort_keys=True, allow_nan=False)
        key = hashlib.sha256(identity.encode()).hexdigest()
        report["alerts"].append(dict(key=key, kind=kind, task_ids=ids, message=message))

    cyclic = set()
    for group in _cycles(active):
        cyclic.update(group)
        alert("deadlock", group, "Circular wait recorded among " + ", ".join(group)
              + ". Resolve the dependencies with the coordinator.")

    for alias, task in sorted(tasks.items()):
        label = f"{alias} ({task['dispatch'] or 'dispatch unconfirmed'})"
        reason = task.get("stopReason")
        if reason == "exited":
            alert("exited", [alias], f"Board records an exited escalation for {label}. "
                  "Verify the dispatch evidence before recovery.")
        elif reason:
            kind = "lost" if reason == "lost" else "escalation"
            detail = "Lost contact with" if kind == "lost" else "Unresolved escalation for"
            alert(kind, [alias], f"{detail} {label}. Exit unproven. "
                  "Check worker-show before acting. Do not retry or reassign.", reason)
        if task["status"] in ("blocked", "active"):
            if not reason and task["status"] == "blocked" and alias not in cyclic:
                waits = sorted(task["waits_for"])
                detail = " waiting for " + ", ".join(waits) if waits else ""
                alert("blocked", [alias], f"{label} is blocked{detail}.", waits)
            idle = None if reason else task["idle"]
            limits = (("timeout", task["deadline"]),
                      ("idle", task["updated"] + idle if idle is not None else None))
            for kind, at in limits:
                if at is None:
                    continue
                if not math.isfinite(at):
                    raise ValueError("Invalid board deadline")
                if at <= now:
                    detail = "deadline reached" if kind == "timeout" else "no recent board update"
                    alert(kind, [alias], f"{label} {detail}. Exit unproven. "
                          "Do not retry or reassign on silence.", at)
                    break  # An overdue hard deadline supersedes a missed heartbeat.
                if report["next"] is None or at < report["next"]:
                    report["next"] = at
    return report


@contextmanager
def _lock(directory):
    # Serialize arming with the timer's final drain/close so an event can
    # never go to a reader that has already decided to exit.
    fd = os.open(directory / ".monitor.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _connected(directory, wake=False):
    try:
        writer = os.open(directory / ".monitor.fifo", os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError as exc:
        if exc.errno in (errno.ENOENT, errno.ENXIO):
            return False
        raise
    try:
        if not stat.S_ISFIFO(os.fstat(writer).st_mode):
            raise ValueError("Expected a local monitor FIFO")
        if wake:
            try:
                os.write(writer, b".")
            except BlockingIOError:
                pass  # The queue is full, a wake is already pending.
        return True
    finally:
        os.close(writer)


def status(directory):
    import board
    directory = Path(directory)
    return dict(diagnose(board.monitor_snapshot(directory)), armed=_connected(directory))


def arm(directory):
    """Notify the current timer or start one. Call only after releasing the board lock."""
    import board
    directory = Path(directory).absolute()
    current = diagnose(board.monitor_snapshot(directory))
    with _lock(directory):
        if _connected(directory, wake=True):
            return
        if current["next"] is None and not current["alerts"]:
            return
        fifo = directory / ".monitor.fifo"
        try:
            os.mkfifo(fifo, 0o600)
        except FileExistsError:
            pass
        # Keep a writer open with the read end so an idle pipe never returns EOF.
        reader = os.open(fifo, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            if not stat.S_ISFIFO(os.fstat(reader).st_mode):
                raise ValueError("Expected a local monitor FIFO")
            subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "_timer",
                              str(directory), str(reader)], pass_fds=(reader,), cwd=directory,
                             start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            os.close(reader)


def _timer(directory, reader):
    import board
    info = os.fstat(reader)
    if not stat.S_ISFIFO(info.st_mode) or not os.path.samestat(info, (directory / ".monitor.fifo").lstat()):
        raise ValueError("Wrong timer descriptor")
    while True:
        report = diagnose(board.monitor_snapshot(directory))
        for alert in report["alerts"]:
            board.monitor_alert(directory, **alert)
        if report["next"] is not None:
            select.select([reader], [], [], max(0, report["next"] - time.time()))
        with _lock(directory):
            try:
                os.read(reader, 65536)
            except BlockingIOError:
                if report["next"] is None:
                    os.close(reader)
                    return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True, metavar="{inspect,arm}")
    for action in ("inspect", "arm", "_timer"):
        command = modes.add_parser(action)
        command.add_argument("directory", type=Path)
        if action == "_timer":
            command.add_argument("reader", type=int)
    args = parser.parse_args()
    if args.action == "_timer":
        _timer(args.directory, args.reader)
        return
    if args.action == "arm":
        arm(args.directory)
    print(json.dumps(status(args.directory), indent=2))


if __name__ == "__main__":
    main()
