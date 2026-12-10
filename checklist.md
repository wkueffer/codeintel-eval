# Agent team checklist

From "Harness Engineering: How to Build AI Agent Teams That Actually Work" (@0xPontiuz). Check before each team run.

- [ ] one writer per file area, everyone else read-only
- [ ] every subagent gets task, output, tools, boundary, done-when
- [ ] plan, decisions and progress live in files, not chat
- [ ] the reviewer sees contract + diff + tests, never the writer's chat
- [ ] "done" requires evidence a script can check
- [ ] team size scales with task size, with a token budget
- [ ] every loop has an exit: max turns, max cost, stop and report
- [ ] destructive actions run in a sandbox with narrow permissions
- [ ] every repeated failure becomes a rule, test or hook
- [ ] one file tells you who owns what right now

## Where the kit covers each item
| # | Item | Kit piece |
|---|------|-----------|
| 1 | One writer per area | reader/reviewer have no edit tools; verifier loses Write/Edit and gets a Bash write-block hook; CLAUDE.md section |
| 2 | Delegation brief | PLAN.md brief blocks; team.md; each agent checks for the five fields |
| 3 | State in files | `.harness/` PLAN, DECISIONS, PROGRESS |
| 4 | Clean-context reviewer | reviewer prompt lists allowed inputs; `omitClaudeMd: true`; team.md says no forks |
| 5 | Evidence for "done" | verifier evidence table and gate |
| 6 | Team size + budget | tier table; PLAN.md budget |
| 7 | Loop exits | `maxTurns` on each agent; max review rounds; stop-and-report |
| 8 | Destructive actions | CLAUDE.md section rule (no enforced sandbox in the kit) |
| 9 | Failures become harness | Lessons list in CLAUDE.md section |
| 10 | One file for ownership | PROGRESS.md owner column |
