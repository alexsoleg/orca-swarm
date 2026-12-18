![Orca Swarm — three orcas following converging paths through the ocean](assets/orca-swarm.webp)

<h1 align="center">Orca Swarm</h1>

**Run a team of Orca agents across providers and test their changes together.** Orca Swarm uses Orca’s native commands to assign work, relay decisions and request an independent review. It sizes the team using independent tasks, available quota and concurrency limits.

[Compare the tools](#which-tool-should-i-use) · [Install](#installation) · [Try it](#example-prompts) · [Choose agents](#choose-the-agents) · [Limitations](#limitations-and-test-coverage) · [Operator guide](SKILL.md)

## Which tool should I use?

**Orca Swarm can combine agents from different providers in the same run.** The coordinator can choose which agent handles each task. The supplied profile pairs OpenAI Codex with Anthropic Claude Code. You can configure other agents enabled on your Orca host. Antigravity Swarm can mix models within its own picker.

For a **manual assignment**, use Orca Orchestration. For **automatic routing across providers**, use Orca Swarm. For a **live discussion on a shared board**, use Antigravity Swarm.

🟢 **Included** · 🟡 **Custom setup** · ⚪ **Undocumented** · 🔴 **Outside this workflow**

Yellow means you supply the workflow or script. White means the guides do not establish support. Scroll sideways on narrow screens.

| What can I do? | 🐋 Orca Swarm | Orca Orchestration | Antigravity Swarm |
|:---|:---|:---|:---|
| **Run Codex and Claude Code together through their own accounts** | 🟢 **Automatic routing** | 🟢 Assign each worker | 🔴 Antigravity picker only |
| **Select other enabled Orca agents** | 🟢 By configuration | 🟢 Any enabled Orca agent | 🔴 Antigravity only |
| Choose different models for different roles | 🟢 Role rules | 🟢 Per worker | 🟢 From the picker |
| **Size the team from Codex and Claude quota** | 🟢 Automatic | 🟡 Custom policy | ⚪ Not listed |
| **Cap workers by host and provider at once** | 🟢 Both limits | 🟡 Custom policy | ⚪ Not listed |
| **Count tokens by task, agent and provider** | 🟢 Codex and Claude | 🟡 Custom reporting | ⚪ Not listed |
| **Detect circular waits between workers** | 🟢 Tracked waits | 🟡 Custom monitor | ⚪ Not listed |
| **Check the reviewed commit and diff before and after tests** | 🟢 SHA-256 check | 🟡 Custom check | ⚪ Not listed |
| Give each author a separate working copy | 🟢 Git worktrees | 🟢 Git worktrees | 🟢 Optional |
| Ask a separate agent to review changes | 🟢 Required | 🟢 By request | 🟢 Verifier |
| Send a reply outside the shared board | 🟢 Private reply | 🟢 Direct mail | 🔴 Board only |
| Follow the full team conversation on a live board | 🔴 Summary only | ⚪ Not listed | 🟢 Live board |

**Which agents can I use?** The [selector](routes.py) checks your approved list against agents installed on each host. The [launcher](launch.py) uses the agent’s defaults or requests an explicit model and effort where supported. See [which agents have been tested](#limitations-and-test-coverage).

See the [Orca Orchestration guide](https://github.com/stablyai/orca/blob/8c9aa9c66a65da4ba5e756c053d2b9e0c3324d1b/docs/site/content/docs/cli/orchestration.mdx), [Antigravity Swarm documentation](https://antigravity.google/docs/swarm/) and [Orca Swarm instructions](SKILL.md) for details. Comparison checked on 18 December 2026. Features vary by release.

## Installation

The coordinator needs macOS or Linux, Git, Python 3.9 or later and a running [Orca](https://github.com/stablyai/orca) session. Sign in to the providers you want to use. Never put credentials in the agent profile. Make sure Orca’s native `orca-cli` and `orchestration` guides are available.

For Claude Code, verify `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` in each selected worktree before passing `--claude-isolated`. Otherwise the selector skips Claude. If you prepare a worktree with `verify.py isolate`, launch one task at a time with `--existing`. See [worktree setup](SKILL.md#placement).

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

For a short question or dependent edits, one agent is usually enough. Choosing the skill never grants access to another provider or machine.

## How a run works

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

### Add another agent

1. Run `"$ORCA_CLI_COMMAND" agent installed --environment local --json` inside Orca. For a paired host, use its exact environment ID instead of `local`.
2. Copy an example to `~/.config/orca-swarm/config.json` or pass a private file with `--config`. An explicit file takes precedence. An `agents` map replaces the default team. Omitting it uses the Codex and Claude profile for compatibility.
3. Use the exact agent ID as a key and grant only the roles you want. An empty role object uses the agent’s own model and effort settings. To request a specific model, use `{"model":"exact-catalogue-id"}` and optionally add `"effort":"high"`. Explicit settings must be confirmed by Orca.

This example assigns two roles to a single agent. Replace `copilot` with an enabled agent ID to use a different worker.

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

**Quota policies.** Use `metered` for providers with compatible Orca usage windows. Codex and Claude require it. A missing or stale reading blocks that route. Use `slots` for other agents when you want an explicit concurrency cap without a quota estimate. Slots default to one per agent. A slot never establishes that an account has tokens left.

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

For metered agents the selector reserves 20 percentage points of quota, plus 10 more for the coordinator’s provider. When two providers have equal headroom and active worker counts, measured usage for the same role can break the tie. This estimates capacity. Actual token usage depends on the work.

## Results and privacy

Each run has a private directory outside the project. It holds `board.md` for progress and decisions, `usage.json` for token counts, and receipts for assignments and messages. Keep this directory and your host configuration private.

Input totals include cache reads and writes. Output totals include reasoning tokens. The report excludes the coordinator and work that cannot be attributed to an agent. Missing evidence is labelled partial or unknown. The totals do not establish a billing amount.

The usage readers inspect local Orca databases and the relevant Codex or Claude session logs. Run directories can contain full task briefs and message text. Keep them out of Git and remove them when recovery and audit records are no longer needed.

Cover illustration generated with ImageGen.

## Limitations and test coverage

| Agent or feature | Evidence | What remains unverified |
|---|---|---|
| Codex | 🟢 Live Orca workers completed coding, messaging and test tasks. | Other model IDs and every remote topology. |
| Claude Code | 🟢 Live local workers completed coding and independent review. | Unattended startup on every paired host. |
| Antigravity | 🟡 The installed Orca agent was selected in a dry run with a prepared Git project. | A live assignment through this selector, its completion receipt and token accounting. |
| GitHub Copilot | 🟡 The installed Orca agent was selected in the same dry run. | A live assignment through this selector, its completion receipt and token accounting. |
| Other enabled Orca agents | ⚪ Synthetic tests cover arbitrary IDs, optional model and effort, scheduling, launch and settlement. | Each client’s real launch, sign-in flow, permissions, model controls and receipts. |

The live Codex and Claude runs used the original two-agent workflow. We ran the local test suite on macOS with Python 3.9 and 3.14 and on Linux with Python 3.10. Orca 1.4.312 was used for local discovery. Tests of the configurable selector include simulated Orca responses. A successful dry run confirms a plan, without proving that the chosen agent can start or finish the task.

- **Runtime compatibility.** The helpers depend on Orca’s CLI and receipt format. An explicit setting that cannot be confirmed prevents acceptance. Client defaults leave the actual model and effort unspecified.
- **Usage.** Only Codex and Claude Code have native token readers here. Other agents report `unknown`. Changes to Orca’s local databases or provider logs can also prevent measurement.
- **Review.** The coordinator must obtain the verdict from an independent reviewer and check the number of tests run. The digest verifies the Git changes, while the reviewer’s identity and the quality of the tests require separate checks.
- **Connectivity.** A lost connection can leave a slot reserved until the coordinator verifies the dispatch outcome. Never start a replacement solely because the original worker went quiet.
