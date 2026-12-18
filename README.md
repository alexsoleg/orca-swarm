![Three orcas following converging paths through the ocean](assets/orca-swarm.webp)

<h1 align="center">Orca Swarm</h1>

**Split a coding task between Codex and Claude Code, then test the changes together.** Orca Swarm uses Orca’s native commands to assign work, relay decisions and request an independent review. It sizes the team using the available quota and the work that can run in parallel.

[Compare the tools](#which-tool-should-i-use) · [Install](#installation) · [Try it](#example-prompts) · [Configure limits](#capacity-and-remote-hosts) · [Operator guide](SKILL.md)

## Which tool should I use?

**Orca Orchestration can start any agent enabled on the worker host.** Orca Swarm currently routes work automatically between **OpenAI Codex and Anthropic Claude Code**, using each provider’s own account and quota. Antigravity Swarm can mix models from its own model picker.

For a **manual assignment**, use Orca Orchestration. For **automatic routing across providers**, use Orca Swarm. For a **live discussion on a shared board**, use Antigravity Swarm.

🟢 **Included** · 🟡 **Custom setup** · ⚪ **Undocumented** · 🔴 **Outside this workflow**

Yellow means you supply the workflow or script. White means the guides do not establish support. Scroll sideways on narrow screens.

| What can I do? | 🐋 Orca Swarm | Orca Orchestration | Antigravity Swarm |
|:---|:---|:---|:---|
| **Run Codex and Claude Code together through their own accounts** | 🟢 **Automatic routing** | 🟢 Assign each worker | 🔴 Antigravity picker only |
| **Start any agent enabled on the Orca host** | 🔴 Codex and Claude Code only | 🟢 Any enabled Orca agent | 🔴 Antigravity only |
| Choose different models for different roles | 🟢 Role rules | 🟢 Per worker | 🟢 From the picker |
| **Size the team using both providers’ remaining quota** | 🟢 Automatic | 🟡 Custom policy | ⚪ Not listed |
| **Cap workers by host and provider at once** | 🟢 Both limits | 🟡 Custom policy | ⚪ Not listed |
| **Count tokens by task, agent and provider** | 🟢 When measurable | 🟡 Custom reporting | ⚪ Not listed |
| **Detect circular waits between workers** | 🟢 Tracked waits | 🟡 Custom monitor | ⚪ Not listed |
| **Check the reviewed commit and diff before and after tests** | 🟢 SHA-256 check | 🟡 Custom check | ⚪ Not listed |
| Give each author a separate working copy | 🟢 Git worktrees | 🟢 Git worktrees | 🟢 Optional |
| Ask a separate agent to review changes | 🟢 Required | 🟢 By request | 🟢 Verifier |
| Send a reply outside the shared board | 🟢 Private reply | 🟢 Direct mail | 🔴 Board only |
| Follow the full team conversation on a live board | 🔴 Summary only | ⚪ Not listed | 🟢 Live board |

**Who can coordinate?** Codex, Claude Code or Antigravity can coordinate an Orca Swarm run. The [worker selector](routes.py) and [launcher](launch.py) only dispatch Codex and Claude Code. To assign a task to another enabled agent, use Orca Orchestration directly. Model and effort controls depend on the agent.

See the [Orca Orchestration guide](https://github.com/stablyai/orca/blob/8c9aa9c66a65da4ba5e756c053d2b9e0c3324d1b/docs/site/content/docs/cli/orchestration.mdx), [Antigravity Swarm documentation](https://antigravity.google/docs/swarm/) and [Orca Swarm instructions](SKILL.md) for details. Comparison checked on 18 December 2026. Features vary by release.

## Installation

The coordinator needs macOS or Linux, Git, Python 3.9 or later and a running Orca session. Sign in to the providers you want to use. Make sure Orca’s native `orca-cli` and `orchestration` guides are available.

For Claude Code, verify `CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1` in each selected worktree before passing `--claude-isolated`. Otherwise the selector skips Claude. If you prepare a worktree with `verify.py isolate`, launch one task at a time with `--existing`. See [worktree setup](SKILL.md#placement).

Clone the repository into a directory you intend to keep.

```sh
git clone https://github.com/alexsoleg/orca-swarm.git
cd orca-swarm
```

From the repository root, link the skill to your clients. Remove any paths you do not use. The installer skips existing files, directories and symlinks.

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

For a quick question, a small fix or a sequence of dependent edits, a single agent is usually enough. Choosing the skill never grants access to another provider or machine.

## How a run works

1. **Agree on the contract.** The coordinator records the baseline commit, existing changes, file ownership and acceptance tests.
2. **Size the team.** The selector checks available models and quota. Tasks without a free slot wait for the next round.
3. **Work in parallel.** Each author gets a separate Git worktree. The coordinator shares team decisions and keeps private replies out of the shared summary.
4. **Investigate blockers.** Inactivity prompts a check. If a host disconnects, its reservation stays in place until the coordinator can verify what happened.
5. **Integrate and review.** The coordinator inspects the patches and combines them in an integration worktree. A new reviewer runs the agreed checks. Fixes get a fresh review.
6. **Verify the result.** The coordinator checks that the reviewed changes still match the digest, reruns the tests and reports results, limitations and observed usage. The skill does not automatically merge or push.

| Role | Model family |
|---|---|
| Implementation | GPT Sol and Claude Sonnet |
| Planning and independent review | GPT Astra or Claude Opus |
| Advice on a difficult decision | Claude Fable, in a separate consultation |
| Focused reading | Claude Haiku |

The selector checks which versions and effort levels are available. If a role cannot run with the authorised providers, credentials and quota, it reports the gap and defers the affected work.

## Capacity and remote hosts

The default is **local execution with up to six workers and three per provider**. Set a lower ceiling in your prompt or make a private copy of [hosts.example.json](hosts.example.json) outside the repository.

| Setting | Effect |
|---|---|
| `maxWorkers` | Caps simultaneous workers, including active reservations from earlier rounds. |
| `perProvider` | Sets separate limits for Codex and Claude Code. |
| `marginPerWorker` | Allocates a planning margin per worker, in percentage points of quota. The default is 10. |
| `hosts` | Replaces the default host list. Include `local` if you also want local workers. |
| `--count` | Caps concurrency, including outstanding reservations. Once applied, this ceiling carries over to later rounds until you change it. |
| `--host`, `--agent` | Restrict a plan or launch to a particular host or provider. |

Replace the placeholder IDs with verified Orca environment IDs and check that every host has the same base commit. The selector can use an authorised remote host to include both providers even when local slots are free. Use `--host local` to keep work on this machine. Remote routing assumes the hosts share the coordinator’s measured provider accounts, so adding machines does not multiply quota. Transferring changes and usage reports requires an authorised connection.

The selector reserves 20 percentage points of quota, plus 10 more for the coordinator’s provider. When two providers have equal headroom and active worker counts, measured usage for the same role can break the tie. This estimates capacity. Actual token usage depends on the work.

## Results and privacy

Each run has a private directory outside the project. It holds `board.md` for progress and decisions, `usage.json` for token counts, and receipts for assignments and messages. Keep this directory and your host configuration private.

Input totals include cache reads and writes. Output totals include reasoning tokens. The report excludes the coordinator and work that cannot be attributed to an agent. Missing evidence is labelled partial or unknown. The totals do not establish a billing amount.

See the [operator guide](SKILL.md) for dry runs, remote setup, recovery and review verification.
