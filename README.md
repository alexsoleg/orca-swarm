# ![Orca Swarm](assets/orca-swarm.webp)

**Orca Swarm coordinates Codex and Claude Code inside Orca.** Give it a task that can be split into independent pieces. It assigns each piece to an agent, checks available quota, and asks a separate reviewer to test the combined changes.

> $orca-swarm Build CSV and JSON importers with up to four coding agents. Both importers must produce identical records and preserve amounts down to the cent.

Four is a ceiling. In this example, two agents can build the importers in parallel. If both need to change the same record type, the coordinator settles that interface first. A reviewer then checks both implementations together, including cases where a rounding error could slip past either importer’s own tests.

[Compare the tools](#which-tool-should-i-use) · [Install](#installation) · [Try it](#example-prompts) · [Configure limits](#capacity-and-remote-hosts) · [Operator guide](SKILL.md)

## Which tool should I use?

**Orca Orchestration** provides the commands for assigning work and exchanging messages. **Orca Swarm** uses those commands and adds a process for choosing a team, tracking decisions and verifying the result. **Antigravity Swarm** runs a team inside Antigravity and gives you a shared conversation board.

| | Orca Orchestration | Orca Swarm | Antigravity Swarm |
|---|---|---|---|
| Best fit | Send a message, assign a specific worker or build your own workflow. | Split a change across providers and test the pieces together. | Follow and coordinate a team in Antigravity’s shared board. |
| Team size | The coordinator decides which workers to start. | Independent tasks, available quota, active reservations and configured limits determine how many start. | The lead agent assembles the team and can create groups. |
| Models | Choose an agent, model and effort level for each supported assignment. | Match roles to available Codex and Claude Code models and their remaining quota. | Workers inherit the chat model by default. You can request another available model. |
| Communication | Use mailboxes, questions, direct replies and group messages. | The coordinator sends decisions through Orca and keeps a Markdown board with delivery receipts. | Agents can mention each other on a shared board visible in the UI and CLI. |
| Blockers | Orca tracks worker activity and reports problems. | A local timer flags circular waits, inactivity and overdue work. The coordinator checks the worker’s state before acting. | A monitor intervenes if the team goes idle before the work is complete. |
| Remote work | Dispatch work to paired Orca servers. | Place tasks on authorised hosts with a prepared checkout of the same commit. | Work in Antigravity environments, including its remote agents. |
| Review | Define your own review and approval steps. | An independent reviewer tests the combined diff. A SHA-256 digest ties the verdict to the base commit and reviewed changes. | A verifier checks changes, runs tests and reports issues to the authors. |
| Usage | Available metrics depend on the worker and runtime. | Report observed tokens per task, agent and provider. Flag partial or missing data. | Active agents consume quota. Agents waiting on the board sleep. |

The most visible difference is the board. In Orca Swarm the coordinator owns a private file, sends workers a summary and relays updates on request. For a live team conversation in Antigravity, use its `/swarm` command.

See the [Orca Orchestration guide](https://github.com/stablyai/orca/blob/main/docs/site/content/docs/cli/orchestration.mdx), [Antigravity Swarm documentation](https://antigravity.google/docs/swarm/) and [Orca Swarm instructions](SKILL.md) for details. Features vary by release.

## Installation

The coordinator needs macOS or Linux, Git, Python 3.9 or later and a running Orca session. Sign in to the providers you want to use. Make sure Orca’s native `orca-cli` and `orchestration` guides are available.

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

Replace the placeholder IDs with verified Orca environment IDs and check that every host has the same base commit. Local slots fill first. Cap them if you want to distribute a small job. Remote routing assumes the hosts share the coordinator’s measured provider accounts, so adding machines does not multiply quota. Transferring changes and usage reports requires an authorised connection.

The selector reserves 20 percentage points of quota, plus 10 more for the coordinator’s provider. When two providers have equal headroom and active worker counts, measured usage for the same role can break the tie. This estimates capacity. Actual token usage depends on the work.

## Results and privacy

Each run has a private directory outside the project. It holds `board.md` for progress and decisions, `usage.json` for token counts, and receipts for assignments and messages. Keep this directory and your host configuration private.

Input totals include cache reads and writes. Output totals include reasoning tokens. The report excludes the coordinator and work that cannot be attributed to an agent. Missing evidence is labelled partial or unknown. The totals do not establish a billing amount.

See the [operator guide](SKILL.md) for dry runs, remote setup, recovery and review verification.
