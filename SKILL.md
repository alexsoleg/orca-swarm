---
name: orca-swarm
description: >-
  Use for $orca-swarm, /orca-swarm or an Orca swarm request. Supports the
  explicitly requested Orca Boost, Orca Teamwork and Orca Pieces modes. Also use in Orca
  for authorised implementation work with independent parallel tasks when
  routing across configured Orca agents, coordination across worktrees or
  independent integration review would help. Skip simple or serial work on automatic selection.
---

# Orca Swarm

## Select the workflow

Keep the user's task and constraints when entering through a shortcut. Set D to
the **physical directory of this root SKILL.md**, including through a symlink.
Read only the selected guide. Keep one chair.

| Request | Action |
|---|---|
| Plain Orca Swarm, or eligible automatic use | Follow the parallel workflow below. |
| `$orca-swarm boost` or `$orca-boost` | [Boost](references/boost.md) for a coupled problem. Challenge a candidate before accepting it. |
| `$orca-swarm teamwork` or `$orca-teamwork` | [Teamwork](references/teamwork.md) for dependent milestones with evidence and handoffs. |
| `$orca-swarm pieces` or `$orca-pieces` | [Pieces](references/pieces.md) (experimental) for checked texts, calculations and reviews outside Git. |

Use the corresponding slash spelling in clients that support it. Never take
over bare `/boost`, `/teamwork`, `/pieces` or an incidental mention. Only Swarm
can be selected automatically. Boost and Teamwork require an explicit request
and may use sequential assignments. They change only the parallelism criterion.
For explanations, comparisons and plan-only requests,
start no workers. With delegation forbidden, work directly within scope and
disclose any independent checks that remain outstanding.

For automatic selection, first check that delegation is allowed, Orca is running,
there are at least two independently testable pieces, and a team would materially
help. Otherwise work directly. A request to explain or compare the skill needs
no workers. Honour explicit provider, budget, location and single-agent limits.
Choosing this skill never grants access to other machines or providers. Require
existing authorisation for each destination and for sharing the task inputs.
For a simple handoff or a named worker use Orca's own orchestration guide instead.

The calling chat chairs one dedicated Orca Run and owns integration and reporting. Dispatched workers follow only their individual tasks. Never nest swarms. Use the user's language. Keep explanations, reviews and dry runs read-only unless changes are requested.

**Only when Pieces is explicitly requested**, continue in the [Pieces guide](references/pieces.md)
and stop reading here. It uses native folder dispatches and file hashes.

Before assigning authors, plan for [reviewer selection](references/coordination.md#choose-a-reviewer).
Repeat this check before each challenge, review or change of ownership.
For Boost and Teamwork use the [private handoff](references/coordination.md#keep-a-private-handoff)
between stages. Record pending review holds there in any mode.
Give a brief reason for each assignment. Report actual settings,
outcomes, rework and any limitations alongside usage.

## Choose a team

Read the local `orca-cli` and `orchestration` guides. Use the executable from `ORCA_CLI_COMMAND`, otherwise `orca-dev` in an Orca development checkout, `orca-ide` on Linux or `orca` elsewhere. Substitute it for ORCA. D is the absolute directory containing this file. The chair needs Python 3.9+ on macOS or Linux, Git and a local Orca session. Set `umask 077`. Keep run data outside the repo in a private local directory on a filesystem with advisory locks and FIFOs.

1. Check scope, provider permissions, project rules, active work, Git root, branch, status, HEAD, baseline and acceptance commands. Define a shared interface, one owner per file, independent tests and a combined test. Keep coupled writes serial. Never switch accounts, enable billing, change global settings or copy a checkout to another host.
2. Choose one task ID per independent piece in priority order, e.g. `csv json xml yaml`. Default to automatic sizing. Respect a user ceiling with `--count N`. It counts previous active waves and the last applied ceiling persists until explicitly changed. The available work, user ceiling, global cap, per-host and shared provider capacities all constrain parallelism. The default profile is local with six slots, three per provider. Read-only planning example:

```sh
python3 -B "$D/routes.py" code --tasks csv json xml yaml --count 4 --coordinator codex --project "$PROJECT"
```

3. Use your actual Orca agent ID as `--coordinator`. Check the approved configuration before deciding who does what. Choose workers yourself when the user delegates this choice. Match skills, available quota, data permissions and existing work. Assign one owner per task. The [default profile](codex-claude.json) uses the newest confirmed Sol or Sonnet for code, Astra or Opus for planning and review, Haiku for reading and separate Fable advice when warranted. Other [configured agents](agents.example.json) can implement, read, plan or review. Never substitute another model for Fable or treat advice as approval.
4. Leave tasks flexible for automatic placement or pass `--assign csv=codex --assign json=claude` to both helpers. Pins require a configured role and installed agent. The default profile also requires confirmed Claude isolation for that example. Use `--agent ID` to restrict the entire wave. Read the selected hosts, settings, skipped routes and deferred tasks before applying. For coding, the planner maximises the number of tasks, then tries to include distinct providers. Replan deferred tasks as slots free up. Applied pins persist on that board for deferred tasks. Change them only with authority to do so. Explain a withdrawal with `withdraw NAME --note TEXT`.
5. Metered profiles require Orca quota readings no older than 15 minutes, a valid 10,080-minute weekly window and the session field. An explicitly null session or inactive zero-use Claude session with an explicitly null reset is marked unknown. Other applicable windows must also have capacity. Reserve 20 percentage points plus 10 more on the coordinator’s provider. Per-agent capacity uses the smallest remaining margin divided by `marginPerWorker` (default 10), rounded down and capped. Lower observed token use can break equal-margin, equal-activity ties when comparable data exists. The policy estimates capacity, never savings.

## Agent configuration

Both helpers use `--config PATH`, otherwise `~/.config/orca-swarm/config.json`, otherwise the bundled profile. An explicit file replaces the personal one. The `agents` map replaces the default team. Use exact IDs from `ORCA agent installed --environment <id> --json`. A slot cap is not provider quota. For agents lacking compatible quota windows explicitly select `"quota":"slots"` and set `perProvider` conservatively (one by default). The IDs `codex` and `claude` require `metered`. Other IDs, including `claude-agent-teams`, do not inherit those account readings. Confirm that client defaults exclude Fable outside its advisory role. Keep accounts, secrets and unapproved hosts out of the config.

Example agent entry: `"copilot":{"quota":"slots","roles":{"code":{},"review":{}}}`. An empty role uses the worker’s defaults and deliberately sends no model or effort flags. For a pinned setting, supply `"model":"exact-id"` and optionally `"effort":"high"`. Check `ORCA agent models --agent ID --environment <id> --json` first. The launcher omits unspecified flags and checks requested settings against Orca receipts. If a client requires an existing workspace or does not accept a flag, prepare the supported route before launch. Never silently retry with different settings. The native `family` selector matches undated numeric GPT or Claude family IDs. Use exact IDs for other catalogues.

## Placement

Use `ORCA host list --json`, `ORCA host name --environment <id> --json` and `ORCA project setups --project <project-id> --environment <id> --json` to verify every destination. PROJECT is the exact Orca Git project ID. The same approved commit must be present on every host. Require one ready setup, known authentication, and permission to send project content, team decisions and specs to each machine and provider. Respect project-specific limits even when another host has capacity.

For nondefault limits prepare a private JSON file from [hosts.example.json](hosts.example.json), remove unused entries and substitute exact environment IDs from this chair. Pass `--config "$CONFIG"` to both helpers. An explicit hosts map replaces the local default. Provider lists on remote hosts assert that they share the chair's measured accounts. Omit unconfirmed accounts. Each agent ID has a shared budget across hosts. Distinct IDs can share an underlying account without sharing a cap. Avoid concurrent aliases for a single limited account. The planner prefers local slots among equally feasible options, but may place a task remotely for provider diversity even when local slots are free. Use `--host local` for strict locality. Optional host `"active":{"codex":1}` reserves extra capacity for outside work, excluding tasks already on this board. Use `--host ID` and `--agent ID` to narrow either plan or launch to an authorised placement, especially for prepared worktrees and repairs. Never store credentials or personal host lists in the skill.

On a paired machine use the installed helpers on that machine, e.g. `~/.agents/skills/orca-swarm/verify.py`, inside its own verified worktree. Before dispatch use the verified connection to compare `git rev-parse --verify "refs/heads/$BRANCH^{commit}"` there and here to BASE. Check the target has a clean tree and the expected origin. Run any temporary advisor guard there before a prepared Claude launch. Preserve active work.

For a remote change use only a verified, authorised transport. For example, after checking the exact host and the receipt's absolute workspace, run the following with literal, individually checked paths. Check the remote HEAD, scoped status and any untracked files before transfer. Review intended additions and use `git add -N -- <new-owned-paths>` only in the disposable worker tree. Capture only the owned diff, validate paths locally and check the integration base again before applying.

```sh
ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "$SSH_HOST" 'cd /verified/worktree && git rev-parse HEAD && git status --porcelain'
ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "$SSH_HOST" 'cd /verified/worktree && git diff --binary --no-ext-diff --no-textconv HEAD -- owned.py' > "$T/owned.patch"
git apply --stat "$T/owned.patch"
git apply --check "$T/owned.patch"
```

Check exit codes, inspect the patch, reject unrelated paths, unexpected modes or symlinks, then apply at integration. Never interpolate unchecked worker output into a command. If no approved transfer or execution route exists, keep that task local.

For Claude and Claude Agent Teams verify `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` in a trusted setting on every selected launch path disabling nested advisors before adding `--claude-isolated`. Otherwise omit the flag, or prepare a clean linked `swarm-*` worktree via `ORCA worktree create --environment <id> --repo id:<repo> --no-parent --name swarm-<unique> --base-branch <base> --setup skip --json` and run `python3 -B "$D/verify.py" isolate` at its root before any edits. This creates a temporary local guard only if absent. Use the exact prepared workspace with `--existing` for one task. Never include the guard in a patch. Workers must check the environment before work. This guard suppresses nested advice only.

## Start and coordinate

Use `ORCA orchestration run-create --environment local --objective "<goal>" --json` or continue the matching Run. Never rebind unrelated work. Set RUN to its ID, T to a **new** private board path and SPECS to a private directory. Record HEAD in BASE. Put one approved UTF-8 file per task in SPECS, e.g. `csv.md`. Include role, baseline, owned paths, interface, acceptance commands, reporting limits, no unrequested network and read-only boundaries. Tell workers to ask via native Orca for new decisions or blockers and to use their assigned dispatch. Do not copy private messages into shared inputs.

```sh
python3 -B "$D/board.py" "$T" init --run "$RUN" --timeout 900
python3 -B "$D/launch.py" "$T" code --coordinator codex --tasks csv json xml yaml --specs "$SPECS" --project "$PROJECT" --base "$BASE" --branch main --count 4
```

The launch example is a dry run. For authorised implementation, add the verified config and isolation flags as applicable, inspect the plan, then repeat with `--apply`. The helper recomputes routes and reserves slots under lock. A metered worker whose quota reading expires in the queue fails before dispatch. Confirm non-execution and plan again with a fresh name and fresh quota. It starts isolated top-level worktrees via Orca, or one exact pre-created worktree with `--existing "repo-id::/absolute/path"`. Each worker checks HEAD before work. Use distinct names per attempt. Never share uncommitted inputs across machines unless expressly approved. Preserve the baseline separately. Start requests are batched four at a time, independently of the live worker ceiling.

The chair owns `state.json` and `board.md`. Every launch carries a roster and the ten most recent public decisions. Long notes are indexed by sequence number. Fetch earlier entries from the full local log, review them and relay only the public decisions workers need. Workers on either machine use native `orchestration ask` or send a handoff for a peer by alias through the chair. Match the actual sender to its dispatch. Relay decisions to current workers with `--to @all`, answer questions using the original message ID and send a requested snapshot with `show --shared` after inspecting it. Private replies and targeted posts are excluded from the shared snapshot. Keep all public notes, including settlement notes, safe for the entire team.

```sh
python3 -B "$D/board.py" "$T" show --shared
python3 -B "$D/board.py" "$T" post --file "$DECISION" --to @all --key contract-v1
python3 -B "$D/board.py" "$T" post --by csv --dispatch "$CSV_DISPATCH" --file "$NOTE" --to json --key csv-to-json-1
python3 -B "$D/board.py" "$T" post --file "$ANSWER" --reply "$MSG_ID" --key answer-1
python3 -B "$D/board.py" "$T" state csv blocked --dispatch "$CSV_DISPATCH" --waiting json --note "Needs final key list"
```

Omit `--to` for a passive team note. Keep each message under 4,000 characters. For large snapshots send just the relevant decisions. The chair sends live-only local group mail or one handoff per dispatch if any recipient is remote. Each delivery gets its own private receipt. Accepted means recorded. For critical handoffs require evidence of receipt in the next report. After errors inspect `send-*/receipt.json` and the CLI recovery instructions. Never resend blindly or reuse a key. Never send acknowledgements, poll mail or inspect terminals to wait.

Orca versions that support immediate delivery can refuse a busy dispatch. If the receipt proves `recipient_busy` and `effectsApplied=false`, answer its pending question with the decision or relay only to that recipient when ready. Other failures remain unconfirmed. Older coordinators with queued delivery only check the dispatch and its Run immediately before sending. That check cannot rule out completion in transit. Prefer replying to a pending question when possible. A group handoff never replaces an answer to a waiting worker.

## Watch and recover

Record actual progress with `state NAME active --dispatch ID --note TEXT`. Use `blocked` with `--waiting` or the observed `--stop-reason lost|exited|finished|start-blocked` for escalations. The event-driven timer checks recorded blocks, cycles, missed board updates and optional `launch.py --deadline-seconds N`. It writes a deduplicated alert and tries to wake the chair via Orca. A verified worker post resets its idle clock. At each new idle or deadline incident the timer requests a targeted worker-show once for a confirmed dispatch, so a finished worker can be identified. No periodic polling. A quiet agent may still be working. Never retry or reassign on silence. Use `python3 -B "$D/monitor.py" inspect "$T"` for diagnosis or `arm "$T"` after a reboot. An idle timer exits when no deadline remains.

For a failed or uncertain start, inspect `job-NAME/receipt.json` and stderr, preserve the mutation ID and follow the installed guide. `board.py "$T" reconcile NAME` registers a recovered valid receipt without starting another agent. For a missing or incomplete receipt use `reconcile NAME --request ID` to retrieve a completed Orca mutation. Local failures before the CLI started release their reservation. For an interrupted or rejected start with no dispatch, only after positive evidence of non-execution and a stopped launcher, record `confirm-no-start NAME --proof TEXT`. A timeout, an absent request or an empty roster cannot establish this. A truncated receipt requires separate proof and the additional `--incomplete-receipt` flag. Keep the original file. Never release a reservation with evidence of a possible dispatch. Preserve the reservation when in doubt. If an interactive prompt blocks startup, tell the user and await Orca's resolution. Verify both home and execution Run IDs for remote work. On worker_done record `state NAME done` or `failed` with dispatch and note. A successful review task can report REJECT. Use `unverified` for success without evidence of explicitly requested settings and withhold acceptance. Client defaults require the correct verified launch agent, dispatch and workspace. Report unspecified settings as defaults, not verified model names. For a missing setting, repeat `state NAME done` after obtaining verified provider evidence. If Orca returns unexpected settings or resolves a default to Fable outside its role, the launcher tracks the dispatch as blocked. Inspect it immediately, never accept its work and mark any success `unverified`. A confirmed model or effort conflict blocks acceptance even if a later report is incomplete. Check the board again after measuring and withhold any result demoted to `unverified`. Never accept a model, effort, workspace or identity mismatch.

## Measure usage

Run `python3 -B "$D/board.py" "$T" usage` after settlement and before closing. Read `usage.json` for dispatch, task, agent (root dispatch), provider and total counts. Read-only host metadata links dedicated sessions to provider records. Input includes cache reads and writes. Output includes reasoning. Do not add these subsets again. Keep unknown values unknown, explain partial coverage and exclude coordinator and unattributed overhead. Only Codex and Claude have local readers. For other agents keep the usage unknown without attempting another provider’s parser.

For each remote alias, run the matching installed `usage.py` on that exact execution host over an already authorised connection. Pass only the generated request. Verify the SSH alias and host key separately. Never copy account data, transcripts or Orca databases. Example for one verified host: Use the actual installed path on the remote machine.

```sh
ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes "$SSH_HOST" 'python3 -B ~/.agents/skills/orca-swarm/usage.py --follow-ups -' < "$T/xml.request.json" > "$T/xml.usage.json"
python3 -B "$D/board.py" "$T" usage --include "$T/xml.usage.json"
```

Pass every remote result again with repeated `--include` on the final measurement. Import only trusted reports from the verified host. If its system SQLite cannot read Orca's schema, use an existing compatible Python on that host. If evidence is insufficient, report the gap. These counters do not represent billed cost or rate-limit percentages.

## Integrate and verify

1. Inspect the actual changes and ownership, including new files. For remote authors first follow the transfer checks under Placement. On each disposable worktree only, use `git add -N -- <new-owned-files>` for reviewed additions and `git diff --binary HEAD -- <owned-paths>` for the scoped patch. Check the base, use `git apply --check` then apply on integration. Resolve overlaps with their owners. Keep the primary checkout untouched until acceptance.
2. In the integration root, run `python3 -B "$D/verify.py" fingerprint`. The digest covers HEAD and the combined Git diff. For ignored files, submodules, binaries with filters or external inputs, separately verify the actual inputs and generated outputs. Send a fresh, independent agent configured for review the combined workspace, acceptance criteria, trusted absolute helper path and test command. Require inspection of the diff, test runs, a recomputed fingerprint, PASS or REJECT and residual risks. A successful worker exit alone never accepts a change.
3. Reproduce failures. For corrections or re-review use a **new tracked task** via `launch.py` with a fresh ID, the original authorised `--host`, `--agent`, `--existing` worktree, same BASE and a narrow spec describing the previous result. Use a fresh agent session in the same workspace. Verify the prior dispatch is final and the outstanding diff matches the reviewed baseline. Never send new work to a settled dispatch outside the board. Every repair reserves capacity, is monitored, receives its own usage and must settle before closing. Integrate only the checked delta, add regression coverage when warranted, and request a new independent verdict. Reassess after two failed repair rounds.
4. Only with a matching independent PASS, rerun the agreed checks at the integration root. Pass the reviewer's actual digest, never a new value substituted after review. The gate compares state and exit status. It cannot authenticate the reviewer or count the tests. Use the project's own runner and discovery path. Repeat for each required command.

```sh
python3 -B "$D/verify.py" gate PASS "$REVIEWED_SHA256" -- python3 -B -m unittest discover -s tests -v
```

5. Check the real test count and scope. Stop on failures, an empty suite, a different diff, or a material unresolved issue. Deliver only the accepted changes in the requested location. Recheck the target baseline and protect unrelated edits. Run relevant checks there too. No automatic push or merge. After all follow-ups settle, run `python3 -B "$D/verify.py" release` only where this run created the guard. Use Orca's cleanup guide and preserve unintegrated work.
6. After all settlement and measurement, use `python3 -B "$D/board.py" "$T" close` to archive this board. Report the actual models, any deferred work, combined results, fixes, remaining limits and where changes live. Report time or quota savings only with comparable measured runs.
