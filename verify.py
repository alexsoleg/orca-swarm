#!/usr/bin/env python3
"""Check an Orca launch or re-test the exact Git diff reviewed in an integration worktree."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def receipt(plan, response, run, workspace, agent, slot=None, *, allow_starting=False, track_only=False):
    require(response.get("ok") is True, "launch failed or uncertain")
    r = response["result"]
    ready = r["state"] == "ready" and r["stage"] == "input_accepted"
    require(r["runId"] == run and (ready or allow_starting and r["state"] == "starting"),
            "wrong run or launch not accepted")
    targets = [e["id"] for e in r["effects"] if e["kind"] == "worktree"]
    require(targets == [workspace], "unexpected worktree")
    expected = [w for w in plan["workers"] if w["agent"] == agent and (slot is None or w["slot"] == slot)]
    require(len(expected) == 1 and isinstance(agent, str) and agent.strip(), "unknown or ambiguous agent")
    requested, effective = (r["launch"][k] for k in ("requested", "effective"))
    for settings in (requested, effective):
        require(isinstance(settings, dict) and settings.get("agent") == agent,
                "missing or changed launch agent")
    # Extra provider metadata does not change the dispatch identity. Never treat it as approval.
    for key in ("model", "effort"):
        wanted = expected[0][key]
        # A client default may be resolved by Orca, but was never an explicit request.
        require(requested.get(key) == wanted, "unexpected requested " + key)
        actual = effective.get(key)
        require(actual is None or isinstance(actual, str) and actual.strip(), "invalid effective " + key)
        require(wanted is None or actual == wanted, "missing or changed effective " + key)
    unexpected = any(s.keys() - {"agent", "model", "effort"} for s in (requested, effective))
    if "fable" in str(effective.get("model")).lower():
        unexpected |= agent != "claude" or "fable" not in str(expected[0]["model"]).lower()
    require(track_only or not unexpected, "unverified launch settings or unexpected Fable default")
    require(r["taskId"] and r["dispatchId"], "missing task or dispatch")
    return dict(agent=agent, model=effective.get("model"), effort=effective.get("effort"),
                extraSettings=unexpected,
                task=r["taskId"], dispatch=r["dispatchId"])


def git(*args):
    return subprocess.check_output(["git", *args])


CONFIG = Path(".claude/settings.json")
GUARD = b'{"env":{"CLAUDE_CODE_DISABLE_ADVISOR_TOOL":"1"}}\n'


def marker():
    return Path(git("rev-parse", "--absolute-git-dir").decode().strip()) / "orca-swarm-guard"


def guarded():
    tag = marker()
    if not tag.exists():
        return False
    require(not CONFIG.parent.is_symlink() and not CONFIG.is_symlink() and CONFIG.is_file()
            and tag.read_text(encoding="utf-8") == str(CONFIG.stat().st_ino) and CONFIG.read_bytes() == GUARD
            and not git("ls-files", "--", str(CONFIG)), "advisor guard changed, inspect manually")
    return True


def isolate(release=False):
    require(Path.cwd().name.startswith("swarm-") and Path(".git").is_file()
            and not git("rev-parse", "--show-prefix").strip(), "use a dedicated linked swarm-* worktree")
    if release:
        require(guarded(), "no owned advisor guard")
        CONFIG.unlink()
        marker().unlink()
        return
    require(not git("status", "--porcelain") and not marker().exists(), "expected a fresh worktree")
    require(not CONFIG.parent.is_symlink(), "unsafe settings directory")
    local = CONFIG.with_name("settings.local.json")
    require(not local.is_symlink() and not local.exists(), "preserve existing local settings")
    CONFIG.parent.mkdir(exist_ok=True)
    with CONFIG.open("xb") as stream:
        stream.write(GUARD)
    with marker().open("x", encoding="utf-8") as stream:
        stream.write(str(CONFIG.stat().st_ino))


def fingerprint():
    require(not git("rev-parse", "--show-prefix").strip(), "run from the integration root")
    require(not git("ls-files", "-u", "-z"), "unmerged paths")
    others = set(git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0")) - {b""}
    if guarded():
        others.discard(bytes(CONFIG))
    require(not others,
            "untracked files: inspect and mark intended additions with git add -N first")
    head = git("rev-parse", "HEAD")
    diff = git("diff", "--binary", "--no-ext-diff", "--no-textconv", "--no-renames", "HEAD", "--")
    require(diff, "empty integration diff")
    return hashlib.sha256(head + diff).hexdigest()


def cumulative(original, checkpoint, *, tree=False):
    """Check a staged reconstruction against the last accepted milestone."""
    head = git("rev-parse", "HEAD").decode().strip()
    for oid, kind in ((original, "commit"), (checkpoint, "tree" if tree else "commit")):
        require(len(oid) == len(head) and re.fullmatch(r"[0-9a-f]+", oid)
                and git("cat-file", "-t", oid).decode().strip() == kind,
                "expected a full " + kind + " ID")
    require(head == original, "wrong original base")
    if not tree:
        ancestry = subprocess.run(["git", "merge-base", "--is-ancestor", original, checkpoint])
        require(ancestry.returncode == 0, "cannot verify checkpoint ancestry from original base")
    digest = fingerprint()
    # A nonempty diff can still be missing an entire earlier milestone.
    require(git("write-tree") == git("rev-parse", checkpoint + "^{tree}"),
            "staged tree differs from the accepted checkpoint")
    require(not git("diff", "--no-ext-diff", "--no-textconv", "--name-only",
                    "--ignore-submodules=none", "--"), "unstaged changes in reconstruction")
    return digest


def gate(verdict, reviewed, command):
    require(verdict == "PASS", "independent review did not pass")
    require(command, "missing acceptance command")
    require(fingerprint() == reviewed, "current diff differs from review")
    subprocess.run(["git", "diff", "--check", "HEAD", "--"], check=True)
    subprocess.run(command, check=True)
    require(fingerprint() == reviewed, "acceptance command changed the reviewed diff")
    return reviewed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    start = modes.add_parser("receipt")
    for field in ("plan", "response", "run", "workspace", "agent"):
        start.add_argument(field)
    start.add_argument("--slot", type=int)
    modes.add_parser("fingerprint")
    combined = modes.add_parser("cumulative", help="check the staged full project diff and print its fingerprint")
    combined.add_argument("original", help="full starting commit ID")
    combined.add_argument("checkpoint", help="full accepted commit ID, or tree ID with --tree")
    combined.add_argument("--tree", action="store_true", help="compare with a saved uncommitted tree")
    modes.add_parser("isolate")
    modes.add_parser("release")
    check = modes.add_parser("gate")
    check.add_argument("verdict", choices=("PASS", "REJECT"))
    check.add_argument("reviewed")
    check.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.mode == "receipt":
        plan, response = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (args.plan, args.response))
        print(json.dumps(receipt(plan, response, args.run, args.workspace, args.agent, args.slot)))
    elif args.mode in ("isolate", "release"):
        isolate(args.mode == "release")
    elif args.mode == "fingerprint":
        print(fingerprint())
    elif args.mode == "cumulative":
        print(cumulative(args.original, args.checkpoint, tree=args.tree))
    else:
        print("PASS", gate(args.verdict, args.reviewed, args.command))


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, AttributeError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit("STOP: " + str(exc))
