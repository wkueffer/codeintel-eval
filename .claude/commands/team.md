---
description: Run the harness team flow (T1 = builder + clean reviewer + verifier; T2 = T1 + parallel read-only readers) for one task, with a budget set up front.
argument-hint: "[T1|T2] <task or <owner>/<backlog-repo>#N>"
disable-model-invocation: true
---

Run the harness team flow for this request: $ARGUMENTS

If no tier is given, use T1. If the tier is T3, say T3 is not installed (it is for broad work only) and use T2.

## 0. Set up the run (lead = you, the main session)
1. Pick a run id: `<YYYY-MM-DD>-<short-slug>`. Create `.harness/runs/<run id>/`.
2. Copy `.harness/templates/PLAN.md` to `.harness/runs/<run id>/PLAN.md`. If no templates folder exists, use the headings from the kit's `templates/PLAN.md`.
3. Create the branch `harness/<run id>` from the default branch.
4. Add a row to `.harness/PROGRESS.md` under In progress (owner: lead).

## 1. Write the contract (lead)
Fill PLAN.md: goal, acceptance criteria (each with the evidence that proves it), out of scope, seats and write rights, and the **budget** (max review rounds = 2 by default; note the token/cost budget). Do not start building until the contract is written.

## 2. Readers (T2 only)
- Split the research into 2-4 non-overlapping slices. Give each `reader` subagent a full brief: TASK, OUTPUT, TOOLS, BOUNDARY, DONE WHEN.
- Start them in parallel as fresh subagents (not forks).
- Save each returned report as `.harness/runs/<run id>/reader-<n>.md`. Use the findings to refine the contract; record choices in `.harness/DECISIONS.md`.

## 3. Build (lead = the only builder)
- Implement on the branch, one writer per file area. Only you write code.
- Add or update tests. For a bug fix, add a test that fails before the fix.
- Run the tests yourself and save the output: `<test command> > .harness/runs/<run id>/test-output.txt 2>&1`.
- Save the diff: `git diff <base>...HEAD > .harness/runs/<run id>/diff.patch` (commit first so the diff is complete).
- Update PROGRESS.md.

## 4. Clean-context review
- Start the `reviewer` subagent as a fresh subagent, **not a fork** (a fork inherits this conversation, which breaks clean-context review).
- Give it only: the path to PLAN.md (contract section), `diff.patch`, and `test-output.txt`. Do not include your reasoning, chat, or a summary of what you did.
- Save its comments as `.harness/runs/<run id>/review.md`.
- If BLOCK: fix the [BLOCK] items, regenerate the diff and test output, and send to a **new** reviewer (do not resume the old one). Count each round.

## 5. Verify (gate on "done")
- Start the `verifier` subagent with the run folder path. It runs the checks itself and maps each claim to evidence.
- Save its report as `.harness/runs/<run id>/verify.md`.
- GATE OPEN requires: every claim has its evidence, and the reviewer said PASS.

## 6. Exit and hand off
Stop when any of these happens:
- GATE OPEN: commit the run folder's PLAN/review/verify files with the branch, push, open a PR, and ask the maintainer to review. Do not merge.
- Budget hit (review rounds used up or cost budget reached): stop and report in PROGRESS.md. Do not retry with more agents.
- Blocked on something outside the repo: record it under Blocked with the owner who can unblock.

Always finish by updating `.harness/PROGRESS.md` (move the run to Done or Blocked, fill the budget log). If the same failure happened before, add a lesson to the "Lessons" list in CLAUDE.md and turn it into a rule, test or hook.
