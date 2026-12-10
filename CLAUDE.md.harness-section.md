<!-- HARNESS SECTION: appended by the harness kit. Edit the Lessons list freely; keep the rules. -->

## Agent team harness

Based on "Harness Engineering: How to Build AI Agent Teams That Actually Work" (@0xPontiuz). Run the team with `/team [T1|T2] <task>`.

### Write rights: one writer per file area
- The main session is the lead and the only builder. It is the only agent that writes code.
- `reader`, `reviewer` and `verifier` subagents never edit source. Parallel readers are fine; parallel writers are not.
- Build on one branch per run: `harness/<run id>`.
- The maintainer does the final code review and merges. Never merge to the default branch yourself.

### Delegation brief for every subagent
Never delegate in one line. Every subagent prompt has all five fields:

```
TASK        what to find or build, one sentence
OUTPUT      the exact format the lead will merge
TOOLS       which tools and sources to use
BOUNDARY    what not to touch, what not to repeat
DONE WHEN   the check that ends the task
```

### Shared state lives in files
- `.harness/runs/<run id>/PLAN.md`: goal, contract (acceptance criteria + evidence), write areas, briefs, budget.
- `.harness/DECISIONS.md`: choices and why. Append-only.
- `.harness/PROGRESS.md`: done / in progress / blocked, with an owner column. The one file that tells you who owns what right now.
- Work tracking is in the project's issue tracker (`<owner>/<backlog-repo>`); records live in the team's docs store. Link the backlog item in PLAN.md.

### Clean-context review
- The reviewer gets only the contract (PLAN.md section), the diff and the test output.
- Never pass the builder's chat, reasoning or summary to the reviewer.
- Start the reviewer as a fresh subagent, not a fork. Do not resume a reviewer for a re-review; start a new one.

### "Done" needs evidence
| Claim | Evidence required |
|---|---|
| "tests pass" | test log attached |
| "UI works" | browser run or screenshot |
| "docs updated" | diff touches docs/ |
| "bug fixed" | failing test now passes |

Only the verifier opens the gate, and only with evidence files in the run folder.

### Team size scales to the task
| Task | Tier / agents |
|---|---|
| One fact or one-line fix | no team (T0) |
| Normal feature or fix | T1: builder + reviewer + verifier |
| Needs research across areas | T2: T1 + 2-4 read-only readers |
| Broad research | T3: delegating lead (not installed) |

### Every loop has an exit
- Set the budget in PLAN.md before starting: max review rounds (default 2), per-subagent `maxTurns`.
- On budget hit: stop and report in PROGRESS.md. Do not retry with a bigger model or more agents.

### Destructive actions
- No force-push, no history rewrites, no deleting branches or data without the maintainer's OK.
- Run risky commands against test data or a scratch copy, with the narrowest permissions that work.

### Failures become harness
When a run fails, find the seat where it broke, name the missing piece, turn it into a rule, test, hook or narrower tool, and commit it.

```
failure seen -> name the missing piece -> rule / test / hook / tool -> commit -> every agent inherits it
```

#### Lessons
<!-- One line per repeated failure: date | what went wrong | the rule/test/hook added | commit -->
