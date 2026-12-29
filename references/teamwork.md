# Orca Teamwork

Use one [Orca Swarm Run](../SKILL.md) with the [private handoff and reviewer
policy](coordination.md). Keep a full `ORIGINAL` commit ID for the entire project.

## Set the scope

Translate the request into milestones and end-to-end checks. Resolve material
ambiguities with the user before starting. Use existing approval where clear.
For each requirement record the input, expected observation, test, owner,
exclusive paths, dependencies and evidence needed. Agree on shared interfaces
first. Reserve a review provider before naming any authors when a different
provider is required. Return to the user for material scope or permission changes.

Example for a format migration with backwards compatibility

| Milestone | Exclusive work | Acceptance evidence |
|---|---|---|
| M1 | Reader and compatibility fixtures | Both formats produce identical records including cents. |
| M2 after M1 | Writer and removal of the obsolete encoder | Round trips preserve cents and the reader still accepts old files. |
| Final | Independent verification of M1 and M2 together | Import an old file, export, then reimport through the real application. |

## Run each milestone

1. Give each independent piece one owner. Parallelise only disjoint work.
   Start dependent tasks in fresh sessions with the accepted inputs and a
   short approved handoff. Keep an exclusive writer for shared paths.
2. Settle the tasks. For writing milestones use the Git procedures below
   to prepare integration. Freeze the candidate. Have a fresh
   reviewer critique the design against the contract, challenge it with a
   failing or edge case and audit each claimed check against the actual result.
   Record the three outcomes separately. One independent review may cover all
   three. Require the code digest or exact evidence references, a verdict
   and residual risks.
3. Reproduce the checks. For writing milestones run the
   [gate](../SKILL.md#integrate-and-verify).
   Recheck settlement and usage. Hold on any unmet requirement. Repair and
   repeat the affected reviews before advancing. Record the accepted state
   and next dependency in the handoff. Never infer acceptance from a green
   task status or a closed board.

### Read-only milestones

For an investigation, freeze the inputs, revisions or hashes, commands,
observations and limitations. A fresh reviewer challenges the interpretation,
checks the evidence and gives a verdict. The chair reproduces it and verifies
that inputs and project files did not change. Record the decision, including
any uncertainty. Reopen or hold an inconclusive requirement. Do not invent a
patch or claim a code gate. For a read-only project repeat this procedure for
a fresh final review of all claims together. In mixed projects include the
evidence in the final audit alongside the cumulative code checks.

## Carry the accepted inputs forward

The chair uses a clean disposable integration workspace and a local Git
repository shared with the author worktrees. Keep a branch at ORIGINAL.
Before each writing milestone save the accepted starting tree ID as PREV
(initially `git rev-parse "$ORIGINAL^{tree}"`). Record each transition,
full IDs and approved patches privately. Unreferenced tree objects may be
pruned. Preserve the patches to rebuild the trees and verify their IDs.

### Without commits

Keep HEAD at ORIGINAL. Use a new registered worktree for each dependent
owner. Use the actual host, repository ID, branch and unique workspace name
as in [Placement](../SKILL.md#placement).

```sh
ORCA worktree create --environment "$HOST" --repo "id:$REPO" --no-parent \
  --name "swarm-$UNIQUE" --base-branch "$BRANCH" --setup skip --json
```

Verify the returned workspace, HEAD and isolation. For M1 start at the clean
baseline. For later milestones restore the accepted
state by replaying the saved patches in order with `git apply --check --index`
and `git apply --index`. Before dispatch require `git write-tree`
to equal PREV and no unstaged changes or untracked inputs. Use `--existing`.
Do not use the shared HEAD-relative patch recipe for incremental edits.

After settlement inspect all paths. In the disposable author tree, stage
only the owned paths, including deletions and additions. Check for unrelated
changes, including in the index. To isolate this milestone even if an earlier
owner created the same file, use the saved trees. Example for one owner

```sh
git add -A -- compat.py
NEXT=$(git write-tree)
git diff --name-status "$PREV" "$NEXT" --
git diff --src-prefix=a/ --dst-prefix=b/ --no-relative --binary --no-ext-diff --no-textconv --no-renames "$PREV" "$NEXT" -- > "$T/m2.patch"
```

Use a unique private patch name per attempt. Review the complete delta
and verify its ownership. Stop for unexpected,
empty or unaccounted changes. In a separate disposable integration worktree
restored to PREV, check and apply that delta exactly once. Keep the prior
accepted workspace untouched until its successor passes.

```sh
git apply --check --index "$T/m2.patch"
git apply --index "$T/m2.patch"
python3 -B "$D/verify.py" cumulative "$ORIGINAL" "$NEXT" --tree
```

Record NEXT and the cumulative digest only after verifying the transition
and passing review. Retain all earlier checks. For parallel pieces use a
common PREV, verify each delta separately, then replay all disjoint approved
deltas in order on PREV to derive the expected combined tree. Compare the
actual integration against that tree. If that is impractical, work serially.

### With authorised local checkpoints

On a disposable branch stage the reviewed files, confirm the fingerprint
and no unstaged changes, and save the index tree ID (`git write-tree`).
Only the chair may commit locally. Verify the resulting tree and sole parent
match the accepted tree and BASE. Record the full commit ID. Set the next
BASE to that checkpoint. Verify the branch resolves to it on every selected
host. Missing commits block that route. Never publish or sync to unblock it.

## Audit the entire project

Reconstruct in a fresh disposable integration workspace at ORIGINAL with a
clean index and working tree. Verify the exact chain against the handoff.
Inspect paths and modes before applying. Use trusted absolute paths, unique
patch names and stop on any error. For checkpoints verify CHECKPOINT is both
the latest accepted full commit ID and the tip of the checkpoint branch.

```sh
git diff --src-prefix=a/ --dst-prefix=b/ --no-relative --binary --no-ext-diff --no-textconv --no-renames "$ORIGINAL" "$CHECKPOINT" -- > "$T/full.patch"
git apply --stat "$T/full.patch"
git apply --check --index "$T/full.patch"
git apply --index "$T/full.patch"
python3 -B "$D/verify.py" cumulative "$ORIGINAL" "$CHECKPOINT"
```

Without commits, replay the saved accepted deltas from ORIGINAL with the
same checks, verifying each expected tree. Use `cumulative "$ORIGINAL"
"$NEXT" --tree` with the final accepted tree ID. Compare against the saved
final digest. The helper proves equality to the supplied object. It cannot
establish that this is the latest accepted object or that it meets the goal.

In both paths recheck all milestone requirements, including earlier
additions and deletions. Stop on missing, stale or empty code changes. Check
ignored and external inputs separately as in the shared guide.

Set BASE back to ORIGINAL and use a matching branch and this exact workspace
for a fresh independent project review. Have the reviewer verify the cumulative
state, run the end-to-end checks and return a verdict and digest. The chair
reruns the gate with that digest and repeats the cumulative check afterwards.
Reopen the earliest affected milestone on failure and invalidate dependent
results. Deliver only after all requirements and reviews still hold.
