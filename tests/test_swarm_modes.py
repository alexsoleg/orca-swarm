"""Exercise the documented mode procedures without starting real workers."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

D = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(D))
import board
import launch
import routes
sys.path.pop(0)


class Modes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_shortcuts_share_one_skill_through_client_links(self):
        for mode in ("boost", "teamwork", "pieces"):
            name = "orca-" + mode
            link = self.root / name
            link.symlink_to(D / "shortcuts" / name, target_is_directory=True)
            skill = (link / "SKILL.md").resolve()
            self.assertIn("name: " + name + "\n", skill.read_text())
            self.assertEqual(skill.parents[2], D)
            for relative in ("SKILL.md", "references/" + mode + ".md", "references/coordination.md"):
                self.assertTrue((skill.parents[2] / relative).is_file())

    def test_private_handoff_survives_board_update_and_close(self):
        path = self.root / "board"
        with patch.object(board, "read_orca", return_value={"runId": "run_example"}), \
                patch.object(board.monitor, "arm"):
            board.init(path, "run_example")
            note = path / "handoff.md"
            with note.open("x", encoding="utf-8") as f:
                note.chmod(0o600)
                f.write("private evidence")
            with self.assertRaises(FileExistsError):
                note.open("x")
            board.atomic(note, note.read_text() + "\nreview held")
            with board.edit(path) as doc:
                board.event(doc, "chair", "milestone", "M1")
            with patch.object(sys, "argv", ["board", str(path), "close"]):
                board.main()
            self.assertTrue(board.snapshot(path)["closed"])
            self.assertEqual(note.read_text(), "private evidence\nreview held")
            self.assertEqual(note.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("private evidence", (path / "board.md").read_text())

    def test_capacity_loss_and_replan_in_same_workspace(self):
        path = self.root / "board"
        (self.root / "challenge.md").write_text("Review the frozen export. No edits.")
        name = "repo::/demo/combined"
        argv = ["launch", str(path), "review", "--coordinator", "chair", "--tasks", "challenge",
                "--agent", "other", "--assign", "challenge=other", "--existing", name,
                "--host", "local", "--base", "a" * 40, "--branch", "topic", "--project", "p",
                "--specs", str(self.root)]
        worker = dict(agent="other", model=None, effort=None, host="local", repoId="repo",
                      task="challenge", ageSeconds=0)

        def result(available):
            plan = dict(projectId="p", workers=[worker] if available else [], assignments={"challenge": "other"})
            return subprocess.CompletedProcess([], 0 if available else 2, stdout=json.dumps(plan))

        with patch.object(board, "read_orca", return_value={"runId": "run_example"}), \
                patch.object(board.monitor, "arm"), patch.object(launch, "start") as start, \
                patch.object(launch.subprocess, "run", return_value=result(True)) as route, \
                patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
            board.init(path, "run_example")
            launch.main()
            route.return_value = result(False)
            with patch.object(sys, "argv", argv + ["--apply"]), self.assertRaisesRegex(ValueError, "eligible"):
                launch.main()
            doc = board.snapshot(path)
            self.assertEqual(doc["deferredAgents"], {"challenge": "other"})
            self.assertFalse(doc["members"])
            route.return_value = result(True)
            launch.main()
            self.assertIn("challenge=other", route.call_args.args[0])
            with board.edit(path) as doc:
                doc["members"]["writer"] = dict(worker, state="pending", existing=name, waiting=[], updated=0)
            with self.assertRaisesRegex(ValueError, "already assigned"):
                launch.main()
            start.assert_not_called()

    def test_chair_excludes_aliases_and_unknowns_then_pins_review(self):
        # The chair supplies these exclusions. Agent IDs carry no vendor proof.
        ids = ["author", "alias", "unknown", "other"]
        config = self.root / "team.json"
        config.write_text(json.dumps({"agents": {
            name: {"quota": "slots", "roles": {"code": {}, "review": {}}} for name in ids}}))

        def preview(role, task, *options):
            argv = ["routes", role, "--config", str(config), "--coordinator", "chair",
                    "--tasks", task, "--host", "local", *options]
            out = io.StringIO()
            with patch.object(routes, "orca", return_value={"agents": [{"id": a} for a in ids]}), \
                    patch.object(routes, "current_repo", return_value="repo"), \
                    patch.object(sys, "argv", argv), redirect_stdout(out):
                status = routes.main()
            workers = json.loads(out.getvalue())["workers"]
            self.assertEqual(status, 0 if workers else 2)
            return [(w["task"], w["agent"]) for w in workers]

        exclusions = ["--busy", "author", "--busy", "alias", "--busy", "unknown"]
        self.assertEqual(preview("review", "challenge", *exclusions), [("challenge", "other")])
        self.assertEqual(preview("review", "challenge", *exclusions, "--busy", "other"), [])
        self.assertEqual(preview("code", "repair", "--agent", "author"), [("repair", "author")])
        self.assertEqual(preview("review", "final", "--agent", "other", "--assign", "final=other"),
                         [("final", "other")])
        self.assertEqual(preview("review", "fallback", "--agent", "author"), [("fallback", "author")])


class Milestones(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root).decode().strip()

    def verify(self, *args, error=None):
        result = subprocess.run([sys.executable, "-B", str(D / "verify.py"), *args],
                                cwd=self.root, capture_output=True, text=True)
        if error is not None:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit(self, title):
        self.git("add", "-A")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", title, "--no-gpg-sign")
        return self.git("rev-parse", "HEAD")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        self.git("config", "core.hooksPath", "/dev/null")
        (self.root / "old").write_text("obsolete\n")
        (self.root / "reader").write_text("before\n")
        self.original = self.commit("baseline")
        (self.root / "compat").write_bytes(b"new\0module")
        self.first = self.commit("first")
        (self.root / "old").unlink()
        (self.root / "reader").write_text("after\n")
        self.last = self.commit("second")
        self.git("checkout", "--detach", "-q", self.original)

    def reconstruct(self, start):
        diff = subprocess.check_output(["git", "diff", "--src-prefix=a/", "--dst-prefix=b/",
                                        "--no-relative", "--binary", "--no-ext-diff",
                                        "--no-textconv", "--no-renames", start, self.last, "--"],
                                       cwd=self.root)
        for extra in (["--check"], []):
            subprocess.run(["git", "apply", "--index", *extra], input=diff, cwd=self.root, check=True)

    def test_reconstruct_review_and_gate_entire_project(self):
        self.git("config", "diff.noprefix", "true")
        self.reconstruct(self.original)
        digest = self.verify("cumulative", self.original, self.last)
        self.assertEqual(digest, self.verify("fingerprint"))
        check = ("from pathlib import Path; assert Path('compat').read_bytes() == b'new\\0module' "
                 "and not Path('old').exists() and Path('reader').read_text() == 'after\\n'")
        self.assertEqual(self.verify("gate", "PASS", digest, "--", sys.executable, "-c", check),
                         "PASS " + digest)
        self.assertEqual(self.verify("cumulative", self.original, self.last), digest)
        (self.root / "reader").write_text("stale\n")
        self.verify("cumulative", self.original, self.last, error="unstaged")
        self.verify("gate", "PASS", digest, "--", sys.executable, "-V", error="diff differs")

    def test_last_patch_alone_has_a_digest_but_omits_a_milestone(self):
        self.reconstruct(self.first)
        self.assertTrue(self.verify("fingerprint"))
        self.verify("cumulative", self.original, self.last, error="staged tree differs")

    def test_dependent_uncommitted_milestones_use_saved_trees(self):
        # M1 adds two files. M2 changes one of them without committing M1.
        for name in ("compat", "fixture"):
            (self.root / name).write_text("v1\n")
        self.git("add", "compat", "fixture")
        prev = self.git("write-tree")
        (self.root / "compat").write_text("v2\n")
        self.git("add", "compat")
        expected = self.git("write-tree")
        self.assertEqual(self.git("diff", "--name-status", prev, expected, "--"), "M\tcompat")
        delta = subprocess.check_output(["git", "diff", "--binary", prev, expected, "--"], cwd=self.root)
        self.git("restore", "--source=" + prev, "--staged", "--worktree", "--", "compat")
        self.assertEqual(self.git("write-tree"), prev)
        for extra in (["--check"], []):
            subprocess.run(["git", "apply", "--index", *extra], input=delta, cwd=self.root, check=True)
        self.assertEqual(self.verify("cumulative", self.original, expected, "--tree"),
                         self.verify("fingerprint"))
        self.verify("cumulative", self.original, prev, "--tree", error="staged tree differs")
        self.verify("cumulative", self.original, self.last, "--tree", error="full tree ID")
        (self.root / "fixture").unlink()
        self.git("add", "-u", "--", "fixture")
        self.verify("cumulative", self.original, expected, "--tree", error="staged tree differs")

    def test_checkpoint_must_descend_from_original(self):
        self.git("checkout", "--detach", "-q", self.last)
        self.verify("cumulative", self.last, self.first, error="ancestry")

    def test_empty_missing_and_wrong_base(self):
        self.verify("cumulative", self.original, self.last, error="empty integration diff")
        self.verify("cumulative", self.original, "0" * len(self.original), error="STOP")
        self.verify("cumulative", self.original, self.last[:40] if len(self.last) == 64 else self.last[:12],
                    error="full commit ID")
        self.verify("cumulative", self.first, self.last, error="wrong original base")
        self.verify("cumulative", "HEAD", self.last, error="full commit ID")


if __name__ == "__main__":
    unittest.main()
