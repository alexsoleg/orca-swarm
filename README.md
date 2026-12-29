![Orca — Swarm, Boost, Teamwork and Pieces. Four orcas follow coloured currents.](assets/orca-swarm.webp)

<h1 align="center">Orca Swarm, Boost, Teamwork &amp; Pieces</h1>

**Coordinate agents across providers in Orca.** Use Swarm for independent code changes, Boost to challenge a diagnosis or fix, Teamwork for dependent milestones and [Pieces](references/pieces.md) (experimental) for texts, calculations and reviews outside Git.

[Pick a workflow](#pick-a-workflow) · [Compare the tools](#which-tool-should-i-use) · [Install](#installation) · [Try it](#example-prompts) · [Choose agents](#choose-the-agents) · [Limitations](#limitations-and-test-coverage) · [Operator guide](SKILL.md)

## Pick a workflow

![Swarm combines parallel work. Boost challenges a fix. Teamwork verifies successive milestones. Pieces checks work against its sources.](assets/workflows.webp)

| What you need | Prompt | What the coordinator checks |
|---|---|---|
| Independent pieces | `$orca-swarm` (default) | Combine the work and test it together. |
| One stubborn bug or disputed diagnosis | [`$orca-swarm boost`](references/boost.md) or `$orca-boost` | Challenge the first explanation with a counterexample. Retest any fix and review it independently. |
| A project with dependencies | [`$orca-swarm teamwork`](references/teamwork.md) or `$orca-teamwork` | Verify each milestone before the next, then test the whole project from the original baseline. |
| Work outside Git (experimental) | [`$orca-swarm pieces`](references/pieces.md) or `$orca-pieces` | Check each output against its sources and have a fresh reader review the exact deliverable. |

Request Boost, Teamwork and Pieces explicitly. Only Swarm is intended for
automatic selection. The shortcut metadata disables implicit invocation in Codex.
Boost and Teamwork adapt [Antigravity Boost](https://antigravity.google/docs/boost/)
and [Teamwork](https://antigravity.google/docs/teamwork/) to Orca.
Pieces uses Orca’s native folder assignments and file hashes. Its coordinator
applies limits manually, normally four workers including readers, two per
provider. The Git workflow, selector and board described below apply to
Swarm, Boost and Teamwork.

## Research with Pieces and Council of Sages

**Does your conclusion survive a change in how you count the data?** A model
can win when every simulation frame has equal weight and lose when every
material has equal weight. The [worked example](https://github.com/alexsoleg/research-cycle#which-model-is-better)
reproduces the reversal in ten lines of Python.

1. Ask [Council of Sages](https://github.com/alexsoleg/council-of-sages) to challenge the comparison before looking at results. Decide which question the experiment should answer.
2. Ask [Pieces](references/pieces.md) to recompute the two averages and have a fresh reader check the table, units and wording against the source.
3. Give a new Council the evidence and limitations. Ask which claim survives and what would falsify it.

[Research Cycle](https://github.com/alexsoleg/research-cycle) connects these stages in a separate experimental skill. For a full run, request both `$research-cycle` and `$orca-swarm pieces`.

## Which tool should I use?

**Orca Swarm can combine agents from different providers in the same run.** The coordinator can choose which agent handles each task. The supplied profile pairs OpenAI Codex with Anthropic Claude Code. You can configure other agents enabled on your Orca host. Antigravity Swarm can mix models within its own picker.

For a **manual assignment**, use Orca Orchestration. For **automatic routing across providers**, use Orca Swarm. For a **live discussion on a shared board**, use Antigravity Swarm.

🟢 **Included** · 🟡 **Custom setup** · ⚪ **Undocumented** · 🔴 **Outside this workflow**

Yellow means you supply the workflow or script. White means the guides do not establish support. Scroll sideways on narrow screens.

| What can I do? | 🐋 Orca Swarm | Antigravity Swarm | Orca Orchestration |
|:---|:---|:---|:---|
| **Mix providers in one team** | 🟢 **Route across enabled Orca agents** | 🔴 Antigravity picker only | 🟢 Assign each worker |
| Run Codex and Claude Code with their own accounts | 🟢 Supplied profile | 🔴 Antigravity only | 🟢 Manual setup per worker |
| Choose a model by role | 🟢 Role rules | 🟢 From the picker | 🟢 Per worker |
| **Size the team from Codex and Claude quota** | 🟢 Automatic | ⚪ Not listed | 🟡 Custom policy |
| **Limit workers by host and agent ID** | 🟢 Both limits | ⚪ Not listed | 🟡 Custom policy |
| **Count tokens by task and agent** | 🟢 Codex and Claude | ⚪ Not listed | 🟡 Custom reporting |
| **Detect circular waits** | 🟢 Tracked waits | ⚪ Not listed | 🟡 Custom monitor |
| **Check the reviewed commit and diff before and after tests** | 🟢 SHA-256 check | ⚪ Not listed | 🟡 Custom check |
| Give each author a working copy | 🟢 Git worktrees | 🟢 Optional | 🟢 Git worktrees |
| Get a separate review | 🟢 Required | 🟢 Verifier | 🟢 By request |
| Reply privately to a worker | 🟢 Direct mail | 🔴 Board only | 🟢 Direct mail |
| Follow the full conversation on a live board | 🔴 Summary only | 🟢 Live board | ⚪ Not listed |

**Which agents can I use?** The [selector](routes.py) checks your approved list against agents installed on each host. The [launcher](launch.py) uses the agent’s defaults or requests an explicit model and effort where supported. See [which agents have been tested](#limitations-and-test-coverage).

See the [Orca Orchestration guide](https://github.com/stablyai/orca/blob/8c9aa9c66a65da4ba5e756c053d2b9e0c3324d1b/docs/site/content/docs/cli/orchestration.mdx), [Antigravity Swarm documentation](https://antigravity.google/docs/swarm/) and [Orca Swarm instructions](SKILL.md) for details. Comparison checked on 18 December 2026. Features vary by release.

## Installation

The coordinator needs macOS or Linux, Git for the code workflows, Python 3.9 or later and a running [Orca](https://github.com/stablyai/orca) session. Sign in to the providers you want to use. Never put credentials in the agent profile. Make sure Orca’s native `orca-cli` and `orchestration` guides are available.

For Claude Code and Claude Agent Teams, verify `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` in each selected worktree before passing `--claude-isolated`. Otherwise the selector skips Claude. If you prepare a worktree with `verify.py isolate`, launch one task at a time with `--existing`. See [worktree setup](SKILL.md#placement).

Clone the repository into a directory you intend to keep.

```sh
git clone https://github.com/alexsoleg/orca-swarm.git
cd orca-swarm
```

From the repository root, link the skill to your clients. The paths below are for Codex, Claude Code and Antigravity respectively. Remove any you do not use. The installer skips existing files, directories and symlinks.

```sh
(
  set -e
  test -f SKILL.md && test -f launch.py && test -f board.py || exit 1
  for root in "$HOME/.agents/skills" "$HOME/.claude/skills" "$HOME/.gemini/config/skills"; do
    mkdir -p "$root"
    if test -e "$root/orca-swarm" || test -L "$root/orca-swarm"; then
      printf 'Skipping existing path %s\n' "$root/orca-swarm"
    else
      ln -s "$PWD" "$root/orca-swarm"
    fi
  done
)
```

All modes work through the main skill. For optional shortcuts,
run this from the same checkout. Keep the shortcut folders in place so their
relative paths resolve. Use only the client directories you chose above.

```sh
(
  set -e
  for root in "$HOME/.agents/skills" "$HOME/.claude/skills" "$HOME/.gemini/config/skills"; do
    if ! test "$root/orca-swarm" -ef "$PWD"; then
      printf 'No matching orca-swarm in %s, skipping\n' "$root"
      continue
    fi
    for name in orca-boost orca-teamwork orca-pieces; do
      test -f "$PWD/shortcuts/$name/SKILL.md" || exit 1
      if test -e "$root/$name" || test -L "$root/$name"; then
        printf 'Skipping existing path %s\n' "$root/$name"
      else
        ln -s "$PWD/shortcuts/$name" "$root/$name"
        printf 'Linked %s\n' "$root/$name"
      fi
    done
  done
)
```

Install the helpers on each paired host you plan to use. To uninstall, remove only the symlinks you created after checking where they point.

Open a new chat inside Orca. Invoke `$orca-swarm` in Codex or `/orca-swarm` in Claude Code. Clients that support automatic skill selection can also pick it for authorised parallel work. Linking the skill in Antigravity makes the instructions available there. Running the workflow still requires Orca.

To update the checkout and run its tests, use the following commands from the repository root.

```sh
git pull --ff-only
python3 -B -m unittest discover -s tests
```

## Example prompts

> $orca-swarm Build CSV and JSON importers with up to four coding agents. Both importers must produce identical records and preserve amounts down to the cent.

Four is a ceiling. In this example, two agents can build the importers in parallel. If both need to change the same record type, the coordinator settles that interface first. A reviewer then checks both implementations together, including cases where a rounding error could slip past either importer’s own tests.

- **Plan only** — “Use Orca Swarm to suggest a split based on available quota. Do not start workers.”
- **Local development** — “Use up to three local coding agents for the reader, exporter and compatibility tests. Review the combined result.”
- **Two machines** — “Use up to two local workers and two on the paired server. Defer tasks if quota runs low. Run the full test suite after integration.”
- **Let the coordinator choose** — “Use the agents in my profile. Decide who should implement each part and who should review it. Explain your choices before starting.”

- **Boost** — “`$orca-boost` Find why the export loses a cent in one locale. Try to disprove the first diagnosis. Do not edit files.”
- **Teamwork** — “`$orca-teamwork` Migrate the reader, then the writer. Check old and new files at each step and run a complete round trip.”

For a short question or a straightforward edit, one agent is usually enough. Choosing the skill never grants access to another provider or machine.

**Review policy.** Prefer a different model provider from all the authors.
If only the same provider is available, the coordinator warns you and uses
a fresh session. Ask for “a different provider required” to wait when that
cannot be verified. [Reviewer selection](references/coordination.md) also
explains how the coordinator records the reason for an assignment, actual
settings, rework and what to resume after an interruption.

**Planning example.** For the same two independent changes, Swarm can use
two authors and one combined review. If the second change depends on the
first, Teamwork can use two authors, two milestone reviews and a final
review. Boost on a single fix can take an author, a challenger and a final
reviewer. These are task counts before repairs. They do not predict cost.

## How a parallel run works

1. **Agree on the contract.** The coordinator records the baseline commit, existing changes, file ownership and acceptance tests.
2. **Size the team.** The selector checks available models and quota. Tasks without a free slot wait for the next round.
3. **Work in parallel.** Each author gets a separate Git worktree. The coordinator shares team decisions and keeps private replies out of the shared summary.
4. **Investigate blockers.** Inactivity prompts a check. If a host disconnects, its reservation stays in place until the coordinator can verify what happened.
5. **Integrate and review.** The coordinator inspects the patches and combines them in an integration worktree. A new reviewer runs the agreed checks. Fixes get a fresh review.
6. **Verify the result.** The coordinator checks that the reviewed changes still match the digest, reruns the tests and reports results, limitations and observed usage. The skill does not automatically merge or push.

## Choose the agents

The coordinator can choose for you. Tell it the goal, the providers you authorise and any constraints on where data can go. It checks which agents are installed, matches roles to your configuration and assigns independent tasks. You can also name an agent for one task or for a whole round.

The [Codex and Claude profile](codex-claude.json) provides the following defaults. The [four-agent example](agents.example.json) adds Antigravity and Copilot. Both are ordinary configuration files. You can replace the entire team.

| Role | Codex and Claude profile |
|---|---|
| Implementation | GPT Sol and Claude Sonnet |
| Planning and independent review | GPT Astra or Claude Opus |
| Advice on a difficult decision | Claude Fable, in a separate consultation |
| Focused reading | Claude Haiku |

### Add or replace agents

1. Run `"$ORCA_CLI_COMMAND" agent installed --environment local --json` inside Orca. If the variable is unset, use `orca` on macOS, `orca-ide` on Linux or `orca-dev` in a development checkout. For a paired host, use its exact environment ID instead of `local`.
2. Copy an example to `~/.config/orca-swarm/config.json` or pass a private file with `--config`. An explicit file takes precedence. An `agents` map replaces the default team. Omitting it uses the Codex and Claude profile for compatibility.
3. Use the exact agent ID as a key and grant only the roles you want. An empty role object uses the agent’s own model and effort settings. To request a specific model, use `{"model":"exact-catalogue-id"}` and optionally add `"effort":"high"`. Explicit settings must be confirmed by Orca.

To **add** an agent, insert its entry into your existing `agents` map and set its cap under `perProvider`. See [the four-agent example](agents.example.json) for the complete file.

To **replace the team** with Copilot alone, use the following profile. A reviewer still needs a fresh session independent of the author.

```json
{
  "agents": {
    "copilot": {
      "quota": "slots",
      "roles": { "code": {}, "review": {} }
    }
  },
  "perProvider": { "copilot": 1 }
}
```

With the four-agent example, this command reserves **no workers**. It previews a Copilot assignment for the CSV importer and lets the coordinator choose an eligible agent for JSON.

```sh
python3 -B routes.py code --coordinator codex --config agents.example.json \
  --tasks csv json --assign csv=copilot --count 2
```

Repeat `--assign TASK=AGENT` to fix more choices. If a requested agent is unavailable, the task waits. An applied assignment follows a deferred task until you change it or withdraw the task. Use `--agent ID` to restrict the entire round. The [operator guide](SKILL.md) explains how to verify the plan before starting workers.

**Quota policies.** Use `metered` for providers with compatible Orca usage windows. The `codex` and `claude` IDs require it. A missing or stale reading blocks that route. Use `slots` for other agents when you want an explicit concurrency cap without a quota estimate. Slots default to one per agent. A slot never establishes that an account has tokens left.

## Capacity and remote hosts

The bundled profile uses **local execution with up to six workers and three per provider**. Set a lower ceiling in your prompt or make a private copy of [hosts.example.json](hosts.example.json) outside the repository.

| Setting | Effect |
|---|---|
| `maxWorkers` | Caps simultaneous workers, including active reservations from earlier rounds. |
| `perProvider` | Caps simultaneous assignments for each configured Orca agent ID across all hosts. |
| `marginPerWorker` | Allocates a planning margin per worker, in percentage points of quota. The default is 10. |
| `hosts` | Replaces the default host list. Include `local` if you also want local workers. |
| `--count` | Caps concurrency, including outstanding reservations. Once applied, this ceiling carries over to later rounds until you change it. |
| `--host`, `--agent` | Restrict a plan or launch to a particular host or provider. |

Replace the placeholder IDs with verified Orca environment IDs and check that every host has the same base commit. The selector can use an authorised remote host to include more providers even when local slots are free. Use `--host local` to keep work on this machine. Remote routing assumes the hosts share the coordinator’s measured provider accounts, so adding machines does not multiply quota. Transferring changes and usage reports requires an authorised connection.

For metered agents the selector reserves 20 percentage points of quota, plus 10 more for the coordinator’s provider. When Codex and Claude have equal headroom and active worker counts, measured usage for the same role can break the tie. Adding agents without token counters does not disable that comparison. This estimates capacity. Actual token usage depends on the work.

## Results and privacy

Each Git workflow has a private directory outside the project. It holds `board.md` for progress and decisions, `usage.json` for token counts, and receipts for assignments and messages. Keep this directory and your host configuration private.

Input totals include cache reads and writes. Output totals include reasoning tokens. The report excludes the coordinator and work that cannot be attributed to an agent. Missing evidence is labelled partial or unknown. The totals do not establish a billing amount.

The usage readers inspect local Orca databases and the relevant Codex or Claude session logs. Run directories can contain full task briefs and message text. Keep them out of Git and remove them when recovery and audit records are no longer needed.

For **Pieces**, opt in on each coordinator with `python3 -B metrics.py enable`
from this clone. Use `python3 -B metrics.py report` to see acceptance, elapsed
time, corrections and worker token coverage. The [local measurement guide](references/metrics.md)
explains quality checks, comparison pairs and how to disable recording.
Ordinary runs alone cannot establish time or token savings.

Illustrations generated with ImageGen.

## Limitations and test coverage

Synthetic tests cover local measurement, incomplete counts and matched comparisons.
Tests cover simulated assignments, review deferral and local Git reconstruction
with and without commits. Walkthroughs cover read-only diagnoses and interrupted
reviews. The existing selector has also been checked in dry runs.
Full live runs of Boost and Teamwork and discovery in every client remain
unverified. See [Pieces trials and open questions](references/pieces.md#what-has-been-tried)
for the separate folder workflow. The table covers the underlying Git workflow. Milestone decisions,
private handoffs and provider checks depend on the coordinator. There is no
automatic account binding, subscription-wide activity count, pacing based
on projected usage or automatic transfer to another Run.

🟢 **Live worker** · 🟡 **Dry run only** · ⚪ **Simulated only**

| Agent | Strongest evidence | What remains unverified |
|---|---|---|
| Claude Code | 🟢 The configurable workflow launched a local Sonnet coding task, verified completion and measured tokens. The earlier workflow also ran independent reviews. | Other roles on the configurable workflow and unattended startup on every paired host. |
| Codex | 🟢 The earlier two-agent workflow completed live local and remote tasks, messaging and tests. | A live task through the configurable selector. |
| Antigravity | 🟡 The selector assigned an installed agent to a task in a dry run. | Live launch, completion and token counts. |
| GitHub Copilot | 🟡 The same dry run selected Copilot for a second task. | Live launch, completion and token counts. |
| Other enabled Orca agents | ⚪ Simulated responses cover additional IDs, optional model and effort settings, scheduling, launch and completion. | Real sign-in, permissions, model controls and receipts for each client. |

We ran the local test suite on macOS with Python 3.9 and 3.14 and on Linux with Python 3.10. Orca 1.4.312 was used for local discovery. Tests of the configurable selector include simulated Orca responses. A successful dry run confirms a plan, without proving that the chosen agent can start or finish the task.

- **Account sharing.** Limits and usage groups follow Orca agent IDs. Two IDs can use the same underlying account. The selector cannot infer that relationship. Use one ID per shared budget or set conservative caps. Claude Agent Teams requires advisor isolation and has no separate usage reader here.
- **Client discovery.** The installer checks paths. Confirm that your client lists the skill in a new session. Linking a skill does not establish worker compatibility.
- **Runtime compatibility.** The helpers depend on Orca’s CLI and receipt format. An explicit setting that cannot be confirmed prevents acceptance. Client defaults leave the actual model and effort unspecified.
- **Usage.** Only Codex and Claude Code have native token readers here. Client defaults require a confirmed effective model and matching records for measurement. Other agents report `unknown`. Changes to Orca’s local databases or provider logs can also prevent measurement.
- **Review.** The coordinator must obtain the verdict from an independent reviewer and check the number of tests run. The digest verifies the Git changes, while the reviewer’s identity and the quality of the tests require separate checks.
- **Connectivity.** A lost connection can leave a slot reserved until the coordinator verifies the dispatch outcome. Never start a replacement solely because the original worker went quiet.
