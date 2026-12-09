# Agent CLIs (harnesses)

The agent CLI is part of what is measured. A code intelligence tool reaches
the model through the CLI's tool list, its system prompt and its habits, so
the same tool can help under one CLI and do nothing under another. In the
first trial of this method, the agent never called the tool unless a written
method told it to. That is a fact about the pairing, not about the tool.

## Rules for more than one harness

1. **Compare arms inside one harness only.** Baseline, method-only and tool
   arms all run under the same CLI and the same model. Never compare a tool
   arm under one CLI with a baseline under another. `report` refuses to merge
   results from two agents or two models.
2. **One verdict per harness and tool.** Report "tool X under CLI A: GO" and
   "tool X under CLI B: STOP" as two lines.
3. **Name the primary harness before running.** It is the CLI your teams
   use. Its verdict is the decision.
4. **A second harness is a replication, run after a GO.** It doubles the run
   count. It answers "does the result hold for the other CLI people use",
   which only matters if there is a result.
5. **A harness the workspace cannot contain is not run on the host.** See the
   requirements below.

## What a harness must be able to do

Check each one on the real binary. Do not take them from documentation.

| Requirement | Why | How this package checks it |
|---|---|---|
| Run headless: one prompt in, a machine-readable event log out | Runs are scripted and scored | `parse` reads the log |
| Read files and search, with no shell and no network tools | A shell can reach the original repository, the fix, and the internet | `preflight` compares the tool list with the adapter's expected list |
| File tools confined to the working folder | The fixed code is elsewhere on the same disk | Paths in every tool call are checked, including calls to the tool server (some tools accept a project path); a run that names an outside path is excluded. This is a detector, not a wall: the confinement itself must come from the CLI |
| Ignore the operator's settings, memory, skills, plugins and hooks | Otherwise each operator measures their own setup | `preflight` fails if any are reported |
| Not pick up instruction files (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`) from the workspace or its parents | A repository could steer the run | `preflight` plants such files with a codeword and fails if the agent returns it without reading a file. For a new harness, first confirm by hand that an unconfined run does return it, or the check proves nothing |
| Not load the operator's personal memory or instruction file | Same reason | By hand: ask a confined run about a rule that only that file contains |
| Load exactly one named tool server from a config the runner writes | Arms must differ only by the tool | Server status is read from the log; a missing or failed server excludes the run |
| Report which tools were called | "The agent never used the tool" is a finding | Tool calls are counted per run |
| Report cost or tokens, and accept a spending cap | Cost is part of the result | Read from the log |
| Accept added instructions without a config file in the workspace | Skills and vendor instructions are arms | Passed on the command line |

If a harness cannot meet the "no shell" or "confined to the working folder"
rows, containment has to come from outside it: run each arm in a container
or virtual machine where the snapshot is the only source code mounted and
the model endpoint is the only reachable network address. The runner does
not do that for you.

## Adding an adapter

Write a class in `codeintel_eval/agents.py` with the same members as
`ClaudeCode` and register it in `ADAPTERS`:

- `name`, `default_model`, `builtin_tools` (the exact tool list a clean run
  should report)
- `version()` the CLI's version string, stored in every results file
- `command(prompt, servers, instructions, model, budget, scratch)` returns
  the argument list. Write any config file under `scratch`, which is outside
  the workspace.
- `parse(stdout)` returns the dictionary described in `ClaudeCode.parse`:
  whether the run started, tool server status, tool calls, paths named,
  cost, tokens, final text, and whether operator configuration was loaded
- `preflight_problems(parsed)` returns a list of what is wrong with a run
  that was started with no tool server

Then, in order:

1. Add a mode to `tests/fake_agent.py` (or a second fake) that prints the
   new CLI's log format, and tests for each exclusion rule.
2. Run `python3 -m codeintel_eval preflight --agent NAME` on the real
   binary. It must print `ok`.
3. Run the demo case with `--runs 3` and read one `run1.jsonl` by hand. Check
   that the tool server connected and that the tool list is what you expect.
4. Only then run real cases.

An adapter that has not passed step 2 on a real binary is not an adapter.

## Status

| Harness | Status |
|---|---|
| Claude Code | Shipped. Passes `preflight` on version 2.1.333. Checked by hand on that version, each with a control: an unrestricted run in a trusted folder returned a codeword planted in `CLAUDE.md` and a restricted run in the same folder did not; an unrestricted run reported a rule from the operator's own memory file and a restricted run did not. `preflight` repeats the first check without the control. Repeat both by hand after a CLI upgrade. |
| Codex CLI | No adapter. Notes below. |
| Others (Gemini CLI, Copilot CLI, Cursor agent, opencode) | Not examined. Apply the requirements table. |

### Codex CLI notes

Read from the project's source and documentation on 2026-12-01. **Nothing
here was run on a real binary.** Verify each line before relying on it.

- Headless mode is `codex exec`, with `--json` for a JSONL event log,
  `--ephemeral` to keep no session files, `--ignore-user-config` to skip the
  user's `config.toml`, and `--ignore-rules`.
- Settings are overridden per run with `-c key=value`, which is also how a
  tool server would be supplied (`mcp_servers.NAME.command=...`).
- **The read-only sandbox does not confine reads.** Its policy grants read
  access to the whole file system and blocks writes and network. Under it,
  the agent can read the original repository, including the fix.
- The shell tool can be switched off (`-c features.shell_tool=false`). Codex
  does most of its file reading through the shell, so check what file tools
  remain before assuming a no-shell run can still read code.
- Newer versions describe permission profiles with `deny_read` paths and
  exact workspace roots. That may give real read confinement. It is the first
  thing to test.
- Codex reads `AGENTS.md`. The `preflight` marker test covers it.

Until read confinement is demonstrated, run Codex only inside a container
with the snapshot as the only source code present.
