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

## Measure when enabled

For each real run that permits local observations, follow the [measurement
guide](metrics.md#coordinator-procedure). Set `D` to the installed Orca Swarm
folder. Before planning run `python3 -B "$D/metrics.py" start --kind "$KIND" --shape "$SHAPE"`
with the actual categories and add `--scope study` for part of a larger study.
If disabled, skip tracking. Otherwise retain the returned key privately and
reuse it on resume. Never measure a preview or start duplicate work.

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

5. **Choose the worker.** Where allowed, use the chair’s sub-agents for its
   own short pieces. Never use one for independent review. A sub-agent can
   inherit another reader’s findings from the chair’s context before it starts.
   Launch a fresh native Orca worker for each independent reading. Also use
   native workers for other assignments and work likely to exceed an hour.
   Give each worker its approved folder, limits, checks and checkpoint location.
   Forbid further delegation. Announce significant starts immediately.
   For long calculations set up step 11 now.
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
9. **Review the delivery.** If tracking, mark the first assembled candidate once
   with `python3 -B "$D/metrics.py" candidate "$KEY"`. Freeze the exact file with SHA-256 or record a
   manifest of every delivered path and digest. Before a series of reviews,
   [test each reader model](#before-a-series-of-reviews). For each verdict,
   start a fresh native Orca worker with read-only access. Never assign this
   role to a sub-agent of the chair. Give the worker only the approved
   sources, criteria and frozen deliverable. Withhold
   other readers’ findings until it reports. If it has already seen them,
   discard that reading and start a fresh worker with isolated inputs.
   Have it inspect the complete result as delivered, including the rendered
   figure, installed text or assembled package. Prefer a different provider
   from all authors. If only the same provider is available, warn before
   starting the fresh native worker. If the user requires another provider,
   wait for a verified one. Record the verdict, evidence and digest.
   Recheck originals and delivered bytes. Any change voids acceptance and
   requires new checks and review.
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

## Before a series of reviews

Plant realistic errors in a separate test copy and include a clean example.
Give the intended reader model both examples without revealing the answer key
or identifying the clean one. Record missed errors and false alarms. For
claims linked by “so”, check which premise actually supports the conclusion,
even when both statements are true.

For each type of error the reader missed, add a targeted check or use a
reader tested on that error type. Repeat the trial for each new model.
Never treat one model’s success as evidence for another. Start fresh native
workers for the actual reviews.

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
retained. For independent review always use a new `worker-start` dispatch.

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
unknown. If tracking, [finish the observation](metrics.md#coordinator-procedure)
with elapsed time, verified issues, rework cycles and dispatch coverage even
for failed or stopped runs. Keep incomplete work open. Do not infer savings.

## What has been tried

- A small worker asked a question, got an answer, finished and took a second
  task with its context. The chair received `worker_done` during a turn and
  was woken by it after a turn ended.
- A program matched 18 of 18 worker quotations to their sources. A fresh
  reader identified 20 ambiguities in a guide before use. A worker spotted
  a sign error in the chair’s brief, motivating step 6.
- A sub-agent asked to read blind reported that another reader’s findings
  were already in its starting context. This prompted the isolation rule
  in steps 5 and 9.
- One rewrite contained four planted changes of meaning. A condition moved to the
  wrong quantity, a cause was invented, “may” disappeared and “so” linked a
  true conclusion to the wrong premise. A second text was clean. No reader
  flagged the clean text. Four readers from one provider, using a mid-tier
  model and a stronger model, each found the first three errors and missed
  the wrong premise. The strongest model from another provider found all four.
  One altered text and one run per reader give an indication only. They
  cannot establish detection rates or rank providers.
- On the same reading, the same mid-tier model found the same three errors
  as a native worker and as a sub-agent. The token counters measured different
  quantities. These trials establish no time or token savings.

Two scenarios remain untested. Can a worker’s question wake the chair after
the chair’s turn ends? Can another worker resume a task deliberately stopped
after more than two hours?
