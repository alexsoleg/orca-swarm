# Orca Boost

Use this sequence for one hard diagnosis or fix. Keep the [shared workflow](../SKILL.md)
and [coordination rules](coordination.md), including the private handoff and
reviewer policy. Within an existing Run the chair can apply a requested Boost
challenge to one difficult part. Keep the same board and ownership.

1. **Define the failure.** Record the expected and observed behaviour, smallest
   reproducer, baseline, allowed changes and what would disprove the leading
   explanation. Separate investigation from permission to fix anything.
2. **Make one attempt.** Give a single owner a bounded `code` task or a
   read-only investigation (`read` or `plan` with a read-only spec). Require
   reproduction steps, evidence, assumptions and unresolved cases. For a fix,
   integrate the scoped candidate and record its fingerprint. Freeze it.
3. **Challenge it.** After settlement send a fresh `review` task the exact
   candidate, claim and criteria. Ask for the strongest plausible alternative,
   a discriminating counterexample and the observed result. The challenger
   must not edit the candidate. A plausible objection without a check remains
   open. The chair reproduces failures and checks what the trial ruled out.
4. **Resolve objections.** For a failed check give the original owner a new
   tracked task in the original settled workspace with the original agent,
   host and BASE. Include the failing case, limit the repair to the cause
   and require a regression check. Rebuild integration from checked patches,
   retest and challenge the new candidate afresh. After two failed repairs
   pause to reassess the hypothesis, scope and cost. Keep unresolved issues open.
5. **Verify the fix.** Require a separate fresh non-writing reviewer to
   inspect and test the complete final candidate, including the counterexample.
   Follow [integration and verification](../SKILL.md#integrate-and-verify).
   The chair reruns the gate with the reviewer's digest and spot-checks a
   nearby case outside the original example. Changes reopen the challenge.

### Read-only ending

Keep inputs fixed. Record exact input revisions or hashes, commands, observations
and limitations in the private handoff. Require an independent challenge verdict
on that evidence and chair reproduction, including a nearby case. If the
evidence conflicts, reopen investigation or report an inconclusive finding.
Stop there. Do not edit the project, manufacture a diff or claim a code gate.

### Example

An export drops a cent only under one locale. The first owner suspects rounding.
Ask the challenger to compare integer and decimal inputs in both locales. A
failure on integers weakens that explanation. Check separators before changing
arithmetic. Report which inputs still fail and how the chair checked them.
