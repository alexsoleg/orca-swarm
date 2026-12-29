# Measuring Orca Pieces

Does the extra review catch mistakes? How long does it take to get an accepted
result? Do matched tasks use fewer tokens? These are different questions.
Routine runs can help answer the first two. A saving needs a comparison.

## Local controls

From the installed Orca Swarm folder, run `python3 -B metrics.py enable` on
each coordinating computer that should keep observations. Use `status`,
`report` or `disable` in place of `enable`. Recording is off by default.
Disabling preserves existing observations and stops updates. The read-only
commands `status` and `report` need no write access. For updates in a sandbox,
use the client's normal permission flow for the private directory. If access
is denied, report the gap and do not relocate observations into the project. The coordinator
follows this procedure during authorised work. There is no background hook.

The local file `~/.local/state/orca-swarm/pieces-metrics/runs.json` holds
random observation keys, start times, categories, outcomes, aggregate counts by provider meter
and optional comparisons. It excludes prompts, filenames, project and dispatch
IDs, model names, transcripts and reviewer comments. The helper uses an
owner-only directory, a lock and atomic writes. It refuses a Git worktree
and makes no network requests. Keep the directory out of sync services.
To erase it, stop all tracking runs, disable recording and delete that local
directory. Each machine has a separate history.

## Coordinator procedure

Skip measurement for explanations, previews, tasks forbidding writes, or
material whose policy does not allow even aggregate observations. Do not start
workers, retry a task or expand scope to fill gaps in the log. If measurement
fails, continue the authorised work and report missing coverage.

1. Set `D` to the installed Orca Swarm directory. Just before planning a real
   Pieces run, choose the main activity (`text`, `review`, `calculation` or
   `analysis`) and dependency structure (`parallel`, `sequential` or `mixed`).
   Use `--scope study` for the Pieces stage of a larger study, otherwise
   `standalone`. Record once on the chair's host. For example

   ```sh
   KEY=$(python3 -B "$D/metrics.py" start --kind analysis --shape mixed --scope study)
   ```

   If the answer is `disabled`, skip all remaining measurement steps. Otherwise
   keep the returned key in the private handoff. Reuse it after a resume.
2. On the first assembled candidate, before independent delivery review, run
   `python3 -B "$D/metrics.py" candidate "$KEY"` once. Skip if no such candidate
   exists. The remaining interval includes review, waiting, rework and rechecks.
3. At settlement count **all native dispatches**, including follow-ups, failed
   attempts and readers. A sub-agent has no native receipt. For supported
   receipts on each execution host, collect a single usage report where allowed.

   ```sh
   umask 077
   python3 -B "$D/usage.py" --follow-ups "$RECEIPT" > "$PRIVATE/usage.json"
   ```

   Pass all relevant root receipts to that command. Keep those reports private,
   separate from the metrics directory. Transfer only authorised counter data.
   On the chair, pass each report once via repeated `--usage` flags. Omit the
   flag if unavailable. Count each verified material defect once and each
   correction cycle once. Exclude preferences, duplicate comments and unverified
   suggestions. Use actual counts in place of the variables below.

   ```sh
   python3 -B "$D/metrics.py" finish "$KEY" --outcome accepted \
     --issues "$ISSUES" --reworks "$REWORKS" --dispatches "$DISPATCHES" \
     --usage "$PRIVATE/usage.json"
   ```

   Use `accepted` only after all required checks of the delivered version.
   Close failed work with `failed` and cancellations or budget stops with
   `stopped`. Leave unresolved work open. If a counter file is invalid, check
   the cause or close without it and disclose the gap. Never use a fabricated
   count. Keep the local history separate from recovery notes.

## Reading the report

`python3 -B "$D/metrics.py" report` groups observations by scope, kind, shape
and execution mode. It displays open and unsuccessful work alongside median
elapsed seconds for accepted results. Wall time includes waits, outages and
pauses. The review median uses only results with a candidate timestamp.
Issues and reworks span closed runs. Finding more issues could mean more
effective review or poorer initial output.

Worker counts cover attributable native turns only. Cache and reasoning
are already included. The helper deduplicates dispatch IDs and rejects
conflicting evidence. Partial counts include observed usage only. Worker tokens are grouped by
meter. An absent meter has no observations. Compare
observed with expected dispatches and inspect the coverage counts.
Even a measured worker subtotal excludes the chair and sub-agents. It cannot
establish a saving, price or quota effect. Unavailable medians appear as `null`.
A study observation covers only the Pieces interval.

## Optional comparison with direct execution

Only run a second arm when explicitly authorised. Predeclare the same input,
target, checks, quality threshold, model settings, budget and equivalent
environment. Randomise the order across examples. Use fresh sessions with no
access to the other answer. Check each outcome blind with the same rubric.
Preserve both failures and successes. Do this on one host. For example, when
the direct arm goes first

```sh
BASE=$(python3 -B "$D/metrics.py" start --kind review --shape sequential --mode direct --pair new)
# Do the direct task and close BASE with finish, including its quality check.
TEST=$(python3 -B "$D/metrics.py" start --kind review --shape sequential --mode pieces --pair "$BASE")
# Run Pieces with TEST as the existing key and close it with finish.
# Only after independent verification of equal conditions and equivalent quality
python3 -B "$D/metrics.py" match "$BASE"
```

The pair key is always the first run's ID. The chair attests comparability.
The script checks compatible categories, different arms, positive durations
and accepted outcomes. It cannot judge scientific equivalence.

Only when independent, complete, comparable single-provider counters exist,
record `python3 -B "$D/metrics.py" total "$KEY" --meter codex --tokens "$TOTAL"`
for **each** arm, using `claude` for a Claude-only measurement. Include chair,
workers, sub-agents, retries, review and fixes on the same accounting basis.
Omit totals for mixed providers, unknown coverage or non-isolated sessions.
Totals are explicit attestations, never inferred from worker logs.

The report gives matched sample sizes, excluded or pending pairs and the
median of paired percentages, `100 × (direct − Pieces) / direct`. Negative
values mean more time or tokens. Token pairs additionally require both totals
from the same meter. Report failures and coverage beside any percentages.
Small or selected samples describe those cases only. Before claiming a general
benefit, evaluate repeated representative tasks, quality regressions, order
effects and uncertainty. This tool provides descriptive statistics only.

## Design references

- [Google Research on scaling agent systems](https://research.google/blog/towards-a-science-of-scaling-agent-systems-when-and-why-agent-systems-work/) motivates separating parallel and sequential tasks.
- [LangSmith experiment comparisons](https://docs.langchain.com/langsmith/compare-experiment-results) illustrate comparing outcomes on matching examples.
- [Inspect evaluation logs](https://inspect.aisi.org.uk/eval-logs.html) distinguish recorded usage and evaluation results. These references add no runtime dependency.
