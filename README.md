# codeintel-eval

Does a code intelligence tool (a code graph, a knowledge graph, an in-house
catalog) help a coding agent see what a change will break? This measures it
on your own code, using defects that already happened.

For each past defect, the agent is shown the change that caused it and asked
what that change affects. It runs once with only file reading and search, and
once per tool. The score is whether the code that actually broke is in its
answer.

Python standard library only. Needs `git`, macOS or Linux, and a supported
agent CLI (Claude Code today; see `docs/HARNESSES.md`).

To run a whole evaluation at a company, follow `docs/IMPLEMENTATION-PLAN.md`.

## Quick start

```sh
python3 -m unittest discover -s tests        # no network, no agent needed
python3 -m codeintel_eval preflight          # one tiny agent run: confirms runs start clean
python3 -m codeintel_eval demo /tmp/demo     # a toy repository with a planted defect
sh tools/setup_codegraph.sh                  # installs one tool under vendor/ only
python3 -m codeintel_eval run arms/codegraph.json /tmp/demo/case.json --runs 3 --out /tmp/demo-out
```

Three runs prove the pipeline works. They are too few for a verdict, and the
report says so.

## What you are trusting

- **An arms file runs commands.** Its `index` and `mcp` entries are executed.
  Review an arms file like code before using one you did not write.
- **A case file is data.** Commit ids, names and folders in it are checked,
  and it cannot make the runner write outside its own folders.
- **Your code goes to the agent's model provider.** Every run sends parts of
  the snapshot to whatever endpoint the agent CLI is signed in to. Get that
  approved for the code in question before the first run.
- **The output folder holds source code.** `run*.jsonl` files are full
  transcripts, including file contents the agent read, and `results.json`
  holds the answer key. Keep the output folder out of any repository and
  treat it like the source itself.
- **A third-party tool is still third-party code.** The runner gives it an
  empty environment and a throwaway home folder, so it gets no credentials
  from the environment. It does not block the tool's network or file access:
  the tool can still read any file your account can, by its full path.
  Values in an arm's `env` are visible in the process list, so never put a
  secret there.
- **A repository folder someone handed you is not a clone.** Its own git
  configuration can run commands when git reads it. The runner closes the
  ways it knows of, and that list is not a guarantee. Clone it yourself
  (`git clone --no-local`) and point the case file at your clone. Where that matters,
  run the whole thing in a container or on a host with no outbound network
  except the model endpoint.

## The procedure

1. **Gates first, no code.** For each tool: does it read your languages, does
   its license allow your use, does your code leave your network. These are
   pass or fail. A tool that fails is not run. See `docs/PLAN-TEMPLATE.md`.
2. **Pick cases.** Use incident records where you have them. Otherwise
   `python3 -m codeintel_eval mine REPO` ranks fix commits by how likely they
   are to be escaped defects. Most fix commits are same-day review rounds and
   do not qualify. You want a change that broke code its author was not
   looking at.
3. **Write each case file** and its answer key before running anything.
4. **Check the ceiling by hand.** Index the snapshot and ask the tool's own
   command line for the answer. Three things can fail separately: the index
   does not hold the answer, the tool's agent interface does not return it,
   or the agent never calls the tool.
5. **Run.** `python3 -m codeintel_eval run ARMS.json CASE.json [CASE.json ...]`
6. **Report.** `python3 -m codeintel_eval report '~/codeintel-eval-out/**/results.json'`
   merges every run and applies the decision rule.

## Case file

```json
{
  "id": "short-name",
  "repos": [
    {"path": "~/src/service-a", "commit": "<defect present, fix absent>", "dir": "service-a"},
    {"path": "~/src/service-b", "commit": "<same moment in time>", "dir": "service-b"}
  ],
  "change": {"dir": "service-a", "commit": "<the change that caused the defect>"},
  "fix_commit": "<for your records; never shown to the agent>",
  "answer_key": [{"file": "service-b/src/Billing.java", "symbol": "applyCredit"}]
}
```

- One repository is the common case: give one entry with `"dir": "."`.
- For a defect that crossed repositories, list each one. They are placed side
  by side in one workspace, and every arm sees the same workspace.
- `answer_key` paths are relative to the workspace top. `symbol` matches the
  last part of a qualified name, so `Billing.applyCredit()` matches
  `applyCredit`. Use `symbol_re` for a regex instead.
- Relative `path` values are resolved from the case file's folder.

Keep case files and results out of this repository if they name private code.

## Arms file

Each arm is one configuration of the agent. See `arms/codegraph.json`.

| Field | Meaning |
|---|---|
| `index` | Command that builds the tool's index, run inside the snapshot. Timed. |
| `mcp` | The tool's MCP server entry. An arm with this is a "tool arm". |
| `instructions_file` | Text added to the agent's instructions (a skill, or what the tool's installer adds). |
| `control` | The arm this one must beat. Default `baseline`. |
| `version` | The tool's version, for the record. Results from arms whose settings differ in any field, this one included, are never merged. |

An arm with none of these is the baseline. `{root}` is the snapshot folder and
`{here}` is the arms file's folder.

If a tool arm gets instructions, add a control arm with the same method and
plain search (see `method-only`). Otherwise the instructions' effect is
credited to the tool.

## Decision rule

Set before running, applied by `report`:

- On one case a tool arm **helps** when it catches the defect in at least 60%
  of its valid runs and beats its control by at least 40 points.
- A tool arm is **GO** (worth more work) when it helps on at least two thirds
  of the cases. Otherwise **STOP**.
- A tool arm whose agent called the tool in fewer than half its runs is
  flagged. It mostly measured the agent alone.
- A run where the agent gave no answer or ran out of budget is a miss. An arm
  is judged only when it and its control each have at least 8 valid runs.
  Until every case is judged the verdict is **INCOMPLETE**, not STOP.
- `report` refuses to merge results from different agents, models, answer
  keys or arm configurations. One report covers one agent and one model.

Thresholds are flags on `report`. Use about 10 runs per arm: in the first
trial of this method, 2 catches in 10 against 1 in 10 looked like a win at 4
runs and was noise.

## Controls built in

- **No path to the fix.** Each arm works in a fresh export of the defect
  commit with a single new commit. The original history is not there. Files
  are written byte for byte from git's objects, so no export rule or filter
  in the repository can hide or alter one. The
  workspace is a temporary folder away from your repositories and results,
  and links that point out of it are removed.
- **One snapshot per arm.** The baseline never sees another arm's index.
- **A clean agent.** No shell, file tools confined to the snapshot, and none
  of the operator's settings, hooks, skills or plugins. Only the arm's tool
  server is loaded. `preflight` checks this on your machine, and also plants
  instruction files to confirm the agent does not pick them up.
- **A clean tool.** Index commands and tool servers start with an empty
  environment and a throwaway home folder.
- **Same model, prompt and tools in every arm.** The prompt is the causing
  change's own subject line and diff. Nothing is paraphrased by someone who
  knows the answer.
- **A capped, ranked answer.** At most 10 locations, scored by where the
  known answer ranks.
- **Excluded runs are listed, not hidden:** agent did not start, the run
  failed for a reason other than a cap, tool server not connected, a path
  outside the snapshot named in any tool call (the tool server's included),
  operator configuration loaded. An arm with more than a fifth of its runs
  excluded is not judged.
- **A dollar cap per run.**

## Limits

- It measures one question: finding what a change breaks. It says nothing
  about code generation quality or speed on other tasks.
- A handful of cases is a direction, not a measurement. Say so when you
  report.
- `mine` finds who wrote the broken lines. The change that broke them may be
  a later commit in between; a person has to pick it.
- A result on one language does not carry to another, and a result with one
  agent does not carry to another agent.
- Scoring matches the file and the last part of the symbol name. Write answer
  keys with that in mind.
- Windows is not supported (tool servers are started through `env -i`).

## Other agents

The agent CLI is part of what is measured: the same tool can help one agent
and not another. `codeintel_eval/agents.py` is the one place that knows how
to start an agent and read its output. `docs/HARNESSES.md` lists what an
agent must be able to do, how to add one, and what is known about Codex.

## Layout

- `codeintel_eval/` the package: `core` (snapshots and runs), `agents`,
  `scoring`, `report`, `mine`, `demo`
- `arms/` tool configurations
- `skills/change-blast-radius/` a skill that tells an agent when and how to
  use a graph tool, and its plain-search control
- `docs/PLAN-TEMPLATE.md` a one-page evaluation plan to fill in
- `docs/IMPLEMENTATION-PLAN.md` the step-by-step procedure, with commands
- `docs/PLAYBOOK.md` operator checklist for a new workstation, with a
  prompt for handing the routine steps to an agent session
- `docs/HARNESSES.md` requirements for agent CLIs and how to add one
- `tools/` tool setup and a pre-publish check for private strings
- `tests/` generated repository and fake agent
- `vendor/` local only, ignored by git. Results go to `~/codeintel-eval-out`
  unless `--out` says otherwise.
