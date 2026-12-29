# Orca Pieces · checked work outside Git (experimental)

Use only on an explicit Orca Pieces request. A piece is a text, calculation,
analysis or document review small enough for one reader to check in full.
Follow the [shared scope and permissions](../SKILL.md#select-the-workflow).
Keep explanations and plans worker-free and respect read-only requests.

Use `ORCA_CLI_COMMAND` when set, otherwise `orca-dev` in an Orca development
checkout, `orca-ide` on Linux or `orca` elsewhere. Substitute that executable
for ORCA. Read its `orca-cli` and `orchestration` guides. Use the existing
folder workspace and native dispatches. Skip the Git workflow, including
the route planner, `launch.py`, the board and diff checks. The chair applies the
approved profile and limits manually. Use one private record outside the
working folder (`umask 077`) and one matching Orca Run for native workers.
Never rebind unrelated work.

## Prepare each piece

1. **List it.** Only the chair edits the list. Keep one row per piece with
   its ID, input, what must stay unchanged, check, owner, output path,
   forbidden paths, token limit and expected finish with time zone. Append
   decisions, attempts, receipts, hashes and outstanding checks privately.
2. **Limit access.** Keep restricted data beyond the worker’s reach. A brief
   or folder selection alone cannot enforce this. Use an isolated location
   with only approved material or keep the piece with the chair. Register a
   unique ID before any authorised one-time action. If its outcome is uncertain,
   reconcile the receipt before doing anything further. Never repeat it on doubt.
3. **Preserve originals.** Hash the source with SHA-256, make an authorised
   working copy and verify it against the hash. Give each writer a separate
   output path. Never overwrite the source. For review only, read the approved
   input in place if copying is disallowed and return findings without edits.
4. **Budget the work.** On the account host read `ORCA account list --json`.
   Record the time and applicable quota margins. Deduct running work and
   pending reviews. Reserve 20 weekly percentage points per provider plus
   10 more on the chair’s provider. For metered routes use the existing
   `capacity` check in [routes.py](../routes.py) as the rule. Require current
   readings (at most 15 minutes old), a valid weekly window, the session field
   and room in all applicable windows. Block missing or stale data. Slots only
   bound concurrency.
   Start at most four agents at once, including readers and sub-agents, with
   at most two per provider. Exceed these defaults only near a verified reset
   with measured room for all commitments and reserves. Honour tighter limits.
   Plan the review before assigning authors. If a different provider is
   required, reserve a verified, available provider outside **all** authors
   (including chair edits and later repairs). If that reservation is required
   and unavailable, wait before any author starts. Recheck at review time.
   Follow only steps 1–2 of the [reviewer policy](coordination.md#choose-a-reviewer).
   Match permitted model and effort to the task, from small for
   mechanical work to medium for clear instructions and strongest for judgement
   and review. Verify effective settings, flag unknowns and hold on unverified pins.

## Dispatch and check

5. **Choose the worker.** Use the chair’s sub-agents for its own short pieces
   where allowed. Use native Orca workers for other assignments, independent
   reviews and anything likely to exceed an hour. Give each the approved
   folder, limits, checks, checkpoint location and no delegation. Announce
   significant starts immediately. For long calculations set up step 11 now.
6. **Check the brief first.** Each worker compares instructions with sources,
   reports every contradiction and pauses affected work. The chair can be wrong.
   Resolve against evidence or ask the user. Correct every affected brief,
   notify all its owners and recheck affected outputs.
7. **Save progress.** After each step save the result, check and next action
   in the assigned space. Before transferring ownership, confirm the prior
   writer has stopped, reconcile one-time actions and verify the checkpoint.
8. **Run reproducible checks.** Use a program wherever possible, e.g. match
   quotations to source passages or recompute totals. For reversible work
   return a failed check once to the same worker with evidence. After a second
   failure stop that worker and escalate to a stronger authorised model or
   the user. Never retry an irreversible action as a repair.
9. **Review the delivery.** Freeze the exact file with SHA-256 or record a
   manifest of every delivered path and digest. A fresh read-only reviewer
   checks the complete result against the inputs, including the rendered figure,
   installed text or assembled package. Prefer a different provider from all
   authors. If only the same provider is available, warn before using a fresh
   session. If the user requires another provider, wait for a verified one.
   Record the verdict, evidence and digest. Recheck originals and delivered
   bytes. Any change voids acceptance and requires new checks and review.
10. **Report in two lines.** State the outcome and location, then who checked
    it and any unresolved limits. Base every claim on reviewed evidence.
11. **Watch long calculations.** Use a scheduler or program to flag overdue
    jobs. Keep it separate from worker messaging. Never poll an agent or
    consume its mail in a script.

Stop work at the token limit, on a second failed check, on access outside the
assigned paths or on repeated log reading without saved progress. Use Orca’s
recovery guide to verify a stop. Silence proves nothing. After a provider
refusal, investigate why and verify permission to share the files before
considering another provider.

## Native dispatch in a folder

For a local worker set WORKSPACE to `current` only if already in the approved folder, or
use its verified `folder:<id>` selector. Set AGENT to the approved Orca ID,
SPEC to the private brief and RECEIPT to a new private file. Verify placement,
provider and isolation before launch. For Claude workers confirm
`CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` on the launch path. Use the installed
guide for model flags and remote placement. Keep the receipt even on failure.

```sh
ORCA orchestration worker-start --environment local --worktree "$WORKSPACE" \
  --agent "$AGENT" --spec-file "$SPEC" --json --full > "$RECEIPT"
```

Check the actual Run, task, dispatch, workspace and settings. Follow the
receipt’s recovery instructions on uncertainty. End the chair’s turn when
there is nothing else to do. Handle `worker_done`, questions and escalations
on delivery. A worker asks and ends its turn. The chair replies by message ID.
For a related follow-up use the owned dispatch, checking whether context was
retained. Always start a fresh session for independent review.

```sh
# Worker
ORCA orchestration ask --question 'The source and brief disagree. Which applies?' --json
# Chair, in response to that question
ORCA orchestration reply --id "$MESSAGE_ID" --body-file "$ANSWER" --json
# Chair, only for a separate, authorised follow-up
ORCA orchestration send --to "dispatch:$DISPATCH_ID" --type handoff \
  --subject 'Check the revised totals' --body-file "$FOLLOW_UP" --json
```

After settlement, where authorised, run
`python3 -B "$D/usage.py" --follow-ups "$RECEIPT"` for supported receipts on
the execution host. Record unsupported, incomplete or unmeasured usage as
unknown. Do not infer savings.

## What has been tried

- A small worker asked a question, got an answer, finished and took a second
  task with its context. The chair received `worker_done` during a turn and
  was woken by it after a turn ended.
- A program matched 18 of 18 worker quotations to their sources. A fresh
  reader identified 20 ambiguities in a guide before use. A worker spotted
  a sign error in the chair’s brief, motivating step 6.

Still untested are a worker question after the chair’s turn ends, the same
piece under equivalent worker and sub-agent conditions, readers facing planted
errors, deliberate interruption and transfer of a task longer than two hours,
and any time or token savings.
