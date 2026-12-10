# PLAN: <run id, e.g. 2026-12-10-rate-limit>

- Backlog item: <owner>/<backlog-repo>#<number>
- Tier: T1 | T2
- Branch: harness/<run id>
- Base: <default branch>
- Started: <YYYY-MM-DD HH:MM ET>

## Goal
<one or two sentences: what will be true when this is done>

## Contract (acceptance criteria)
Each criterion names the evidence that proves it. The reviewer and verifier check against this list only.

| # | Criterion | Evidence required | Write area |
|---|-----------|-------------------|------------|
| 1 | <behavior> | test log attached | src/ |
| 2 | docs updated | diff touches docs/ | docs/ |

## Out of scope
- <what must not change>

## Seats and write rights
| Seat | Agent | Reads | Writes | Status |
|------|-------|-------|--------|--------|
| Lead + builder | main session | all | everything in the write areas, this run folder | |
| Reader 1 (T2) | reader | all | nothing (lead saves its report) | |
| Reader 2 (T2) | reader | all | nothing (lead saves its report) | |
| Reviewer | reviewer | contract, diff, test output | nothing (returns comments) | |
| Verifier | verifier | all | logs in this run folder only | |
| Final review + merge | Maintainer | PR | merge | |

Only one writer per file area. Parallel readers are fine; parallel writers are not.

## Delegation briefs
One block per subagent.

### Reader 1
```
TASK        <what to find, one sentence>
OUTPUT      <exact format the lead will merge>
TOOLS       Read, Grep, Glob (WebFetch/WebSearch if external)
BOUNDARY    <what not to touch, what not to repeat>
DONE WHEN   <the check that ends the task>
```

### Reviewer
```
TASK        Judge the diff against the contract in this PLAN
OUTPUT      Comments with [BLOCK]/[NOTE], ending in PASS or BLOCK
TOOLS       Read, Grep, Glob on PLAN section, diff.patch, test-output.txt
BOUNDARY    Do not use the builder's chat or reasoning; do not edit
DONE WHEN   Every acceptance criterion marked met / not met / can't tell
```

### Verifier
```
TASK        Run the checks and map each claim to evidence
OUTPUT      Claims-vs-evidence table, ending in GATE OPEN or GATE CLOSED
TOOLS       Bash (tests, builds), Read, Grep, Glob
BOUNDARY    Do not edit source, do not fix, do not push or merge
DONE WHEN   Every claim has evidence or is marked MISSING
```

## Budget (set before starting)
| Limit | Value |
|-------|-------|
| Max subagent rounds (build -> review -> fix) | 2 |
| Max turns per subagent | set by `maxTurns` in each agent file (reader 20, reviewer 20, verifier 25) |
| Token / cost budget | <e.g. ~4x a single-agent run for T1, more for T2> |
| On budget hit | stop and report in PROGRESS.md; do not retry |

## Exit
The run ends when the verifier returns GATE OPEN (PR ready for the maintainer), the budget is hit, or a BLOCK survives the last fix round. Record the outcome in PROGRESS.md.
