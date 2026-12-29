# Coordination across stages

Use the [shared workflow](../SKILL.md) for permissions, placement, isolation,
dispatch, measurement and recovery. These decisions belong to the chair. No
helper enforces a stage transition or infers the model provider from an agent ID.

## Choose a reviewer

Plan before any writing or investigation. For a strict request, identify
at least one eligible reviewer provider and keep it out of all author
assignments, including later repairs, milestones and chair edits. For example,
with only two providers, keep all writes on one and reserve the other for
review. This reserves a role only. Recheck capacity at dispatch. If infeasible, flag
the conflict before dispatch and wait. Recheck before changing ownership.
The chair cannot review its own Run. A fresh worker on the chair's provider
may review when that provider satisfies all author and user constraints.

1. List every author of the candidate, including earlier milestones, repairs
   and any chair edits. For an investigation include the authors of the claim.
   Identify their model providers from verified settings. Two agent IDs can
   share a provider. Different models, machines or accounts alone prove nothing.
2. Require a fresh, read-only review session with no authorship of the result.
   Prefer another authorised provider with a verified model. If only a shared
   provider is available, warn **before** dispatch and use a separate session.
   If provider identity cannot be established, warn that provider separation
   is unverified before using an otherwise authorised fresh session.
   Respect narrower user constraints. For an explicit different-provider request,
   exclude **all** authors' providers and unknowns. For a named reviewer honour
   the exact pin. If a requirement cannot be confirmed, wait and report why.
   Never substitute, count the chair as independent or relax the request on retry.
3. Preview capacity on the verified host of the prepared review workspace.
   Keep the same profile, ceiling, host and isolation flags for selection,
   launch preview and apply. Add `--claude-isolated` to all three commands
   only after verifying isolation there if considering a Claude reviewer.
   Set REVIEW_HOST to the exact workspace host. Use the approved CONFIG and
   CEILING, omitting the corresponding flag throughout if using defaults.
   In this example the only author used Claude, the local
   profile contains only Codex and Claude, and the chair is Codex. Replace
   these IDs and repeat `--busy ID` for each excluded ID, including aliases.
   With no eligible ID, hold before launching. Recheck profile, vendor and
   model, including client defaults that can change. A strict review needs
   evidence the selected route is bound to an eligible provider before launch.

```sh
python3 -B "$D/routes.py" review --board "$T" --coordinator codex \
  --tasks challenge1 --host "$REVIEW_HOST" --project "$PROJECT" --busy claude \
  --config "$CONFIG" --count "$CEILING"
```

4. `--busy` is only for the selector. Pin one permitted agent and host on
   **both** the launch preview and apply. Use `--assign` as well to persist
   the task pin if deferred. Carry the same config, ceiling, branch and verified
   isolation options through every step. Here `REVIEW_WS` is the exact settled
   Orca workspace ID containing the frozen candidate at BASE. A new worktree
   from the branch alone would omit uncommitted changes.

```sh
python3 -B "$D/launch.py" "$T" review --coordinator codex --tasks challenge1 \
  --agent codex --assign challenge1=codex --host "$REVIEW_HOST" --existing "$REVIEW_WS" \
  --config "$CONFIG" --count "$CEILING" \
  --branch "$BRANCH" --base "$BASE" --specs "$SPECS" --project "$PROJECT"
```

5. Inspect the dry plan, then repeat with `--apply` only when authorised.
   Verify the actual dispatch, distinct session, workspace, requested and
   effective settings and provider against the constraints. Stop on conflict.
   Require a read-only spec, exact inputs and checks, no edits or delegated
   work and a written verdict with evidence. Role labels do not restrict writes.
   Verify the inputs again afterwards. Invalidate affected verdicts on change.
   Keep the initial review pin for re-review unless a change is authorised.

## Keep a private handoff

For Boost, Teamwork and any pending review hold (even a preview that never
reaches the board) the chair maintains `$T/handoff.md` outside Git.
Use the private board directory (0700), `umask 077` and a 0600 file. Create
it exclusively on a new run. Update the complete record atomically, retaining
earlier entries. Never edit generated `board.md` or `state.json`. Record before
each dispatch, on settlement, before context runs low and at each decision.

```text
Run / board / mode / original commit / approved goal and exclusions
Stage / requirement and objective check / dependencies / decision
Task and parent attempt / role / owner and paths / host / workspace / BASE
Branch / approved config path and digest / ceiling / exact pins / isolation evidence
Requested agent, model, effort / placement reason, skips or hold / provider
Mutation and dispatch IDs / actual session and settings / state / usage gaps
Evidence paths, digest, verdict and test counts / checkpoint / unresolved risks
Outcome / repair count / next action and person responsible
```

Use a private file UPDATE containing the complete new record. Run the
following with ACTION set to `create` once, then `update` as the sole chair.
Use trusted Python and the physical skill directory. Inspect the old record
and preserve its contents. Stop on any error.

```sh
python3 -I -B - "$D" "$T" "$UPDATE" "$ACTION" <<'PY'
from pathlib import Path
import os, sys
os.umask(0o077)
sys.path.insert(0, sys.argv[1])
import board
dest = Path(sys.argv[2]) / "handoff.md"
data = Path(sys.argv[3]).read_text(encoding="utf-8")
if sys.argv[4] == "create":
    with dest.open("x", encoding="utf-8") as record:
        record.write(data)
elif sys.argv[4] == "update" and not dest.is_symlink() and dest.is_file():
    if not data.startswith(dest.read_text(encoding="utf-8")):
        raise SystemExit("preserve handoff history")
    board.atomic(dest, data)
else:
    raise SystemExit("check handoff path and action")
PY
```

Keep unknowns explicit. Omit secrets and private message bodies. Share only
approved extracts. A new chair needs authority and exclusive control of the
**same** Run. This file cannot rebind the Run or transfer control automatically.

On resume revalidate isolation, capacity, current permissions and config.
Compare `board.py "$T" show --json` with the current Run, receipts,
workspaces, commits and evidence. Resolve discrepancies before dispatch.
Reconcile uncertain starts as in [recovery](../SKILL.md#watch-and-recover).
Never replace a silent worker. If capacity disappeared on apply and the board
lists a deferred task with no dispatch or reservation, replan that same name,
spelling and pins. Use fresh IDs for actual new attempts. Report holds until
resolved or explicitly withdrawn. For an authorised pin change, supply
the new `--assign TASK=ID` and matching `--agent ID` during preview and
apply. For an authorised withdrawal of a deferred task use
`python3 -B "$D/board.py" "$T" withdraw NAME --note "reason"`.
Withdrawal never satisfies a requirement. Check the handoff for holds
before acceptance and close, including holds absent from the board.

After every stage settle the tasks, measure usage and reread the board.
A completed review can reject the result. A failed, blocked, unverified or
missing required result prevents advancement until a valid replacement
supersedes it. Recheck all dependencies after demotions or changes. Closing
the board is administrative and cannot establish acceptance.
