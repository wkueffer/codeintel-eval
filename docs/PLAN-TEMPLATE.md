# Evaluation plan: does code intelligence help our agents?

Fill in the brackets. Keep it to this page.

## Question

Does a coding agent with [tool] find code affected by a change that the same
agent misses without it, on our code?

## Decision

One of two outcomes, by [date]:

- **Dig further:** the tool helps on at least [2 of 3] cases.
- **Good experiment, stop:** it does not.

"Helps" on a case means the tool arm catches the defect in at least 60% of
runs and beats its control by at least 40 points. A run with no answer is a
miss. An arm is judged only with at least 8 valid runs in it and in its
control. This rule is fixed before any run.

## Harness

| | Primary (its verdict is the decision) | Replication (only after "dig further") |
|---|---|---|
| Agent CLI and version | [ ] | [ ] |
| Model | [ ] | [ ] |
| Passes `preflight` | | |

Arms are compared inside one harness only.

## Gates (pass or fail, checked before any run)

| Gate | [Tool A] | [Tool B] |
|---|---|---|
| Reads the languages in scope: [list] | | |
| License allows use at a company | | |
| Source code stays inside our network | | |
| Works with our source host and agent | | |
| Pinned version approved for install | | |

A tool that fails a gate is not run. Record why.

## Data handling

- Model endpoint that will receive source code: [ ]. Approved by: [ ].
- Machine or container the runs happen on: [ ]. Outbound network: [ ].
- Where run output is stored (it contains source code): [ ]. Deleted or
  archived by: [date].

## Cases

[Three] past changes that broke something elsewhere, from [incident records].
For each: the commit that caused it, the code that broke (the answer key),
and the fix. Answer keys are written before any run and are never shown to
the agent or put in an index.

| Case | Language | Same repo or cross-repo | Answer key written |
|---|---|---|---|
| | | | |

## Arms

| Arm | What it is | Compared against |
|---|---|---|
| baseline | Agent with file reading and search only | |
| method-only | Baseline plus a written method for tracing a change's effects | |
| tool as shipped | Tool plus the instructions its installer adds | baseline |
| tool with skill | Tool plus the same written method | method-only |

Same agent, model, prompt and code in every arm. [10] runs per arm per case.

## What gets reported

One table per case: caught or missed, share of runs that used the tool, cost
and time per run, index build time. One line per tool: GO or STOP.

## Cost and time

About [arms] x [cases] x [runs] agent runs. In the first trial of this method
a run cost about $0.20 and took about 35 seconds. Finding clean cases takes
longer than running them.

## Out of scope for this round

[Other tools, other languages, cross-repo cases, anything that needs a
purchase or a vendor agreement.] These wait for a "dig further".
