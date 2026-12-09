# Implementation plan: running an evaluation with this repository

A step-by-step procedure for answering one question at a company: is a code
intelligence tool worth more work, or was this a good experiment that ends
here? Each phase has an exit check. Do not start a phase until the one before
it passes.

Budget for three cases, four arms, ten runs: about 120 agent runs, roughly
$25 to $40 in model spend, and under two hours of machine time. The people
time is in phases 1 and 3. Expect three to five working days end to end,
most of it waiting on approvals and finding cases.

## Roles

| Role | Does |
|---|---|
| Owner | Runs the phases, writes the readout |
| Case author | Picks the defects and writes the answer keys. Ideally not the owner, and never someone tuning the skill or the arms |
| Approver | Signs the filled-in plan before any run |

## Phase 0: approvals (no code runs)

1. Copy `docs/PLAN-TEMPLATE.md` and fill in the question, the decision date,
   the primary harness and the tools.
2. Fill in the gates table for each tool from the vendor's own pages:
   languages, license, where code goes, and what it needs installed.
3. Get these three answers in writing:
   - The model endpoint the agent CLI uses may receive the source code in
     scope.
   - Each third-party tool, at a pinned version, may be installed on the
     machine that will run it. Follow your company's intake for outside
     software.
   - Where run output may be stored. It contains source code.
4. Drop every tool that fails a gate, and write down why.

**Exit check:** a filled-in plan with the gates table complete, the three
approvals attached, and the approver's sign-off. The decision rule in the
plan is now frozen.

## Phase 1: machine setup (about an hour)

Use a machine or container that holds only what the evaluation needs. Best is
a host whose only outbound network access is the model endpoint, and that
has no other checkout or tool index of the repositories under test. A graph
tool that can be pointed at another indexed copy would be reading the fixed
code; the runner excludes such a run when it sees one, and a clean machine
makes it impossible.

```sh
git clone <this repository> && cd codeintel-eval
python3 -m unittest discover -s tests       # must end with OK
python3 -m codeintel_eval preflight         # must print "ok: clean start"
python3 -m codeintel_eval demo /tmp/demo
sh tools/setup_codegraph.sh                 # one pinned release, under vendor/ only
python3 -m codeintel_eval run arms/codegraph.json /tmp/demo/case.json --runs 3 --out ~/eval-out/demo
```

Then read `vendor/codegraph-instructions.md` (it becomes part of an agent's
instructions) and one `run1.jsonl` from a tool arm.

For a tool other than CodeGraph, copy `arms/codegraph.json`, change the
commands, and set the `version` field of each tool arm to the tool's exact
version. That field is what keeps results from two versions from being
merged; the `_about` line is a note only. An arms file runs commands, so it
gets a code review.

**Exit check:** tests pass; `preflight` prints `ok`; the demo report shows
every arm with 3 of 3 valid runs and each tool arm with its server connected;
the output folder is outside every repository.

## Phase 2: choose the cases (the slow part)

You need three past changes that broke code their author was not looking at.

1. Start from incident records, escaped-defect reports or reverts. Where
   there are none, list candidates:
   ```sh
   python3 -m codeintel_eval mine ~/src/some-repo --top 25
   ```
   Most "fix" commits are same-day review rounds and do not qualify. In the
   first trial of this method, about seventy fix commits yielded one case.
2. For each candidate, a person identifies three commits: the change that
   caused the defect, the last commit where the defect exists and the fix
   does not, and the fix.
3. Reject a candidate if the causing change's own diff touches the function
   that broke. The answer would be in the prompt.
4. Write the case file (format in the README) and its answer key: the file
   and function that had to change. Use the names as they are in the code.
5. Keep case files in a private folder outside this repository.
6. Point each case at a clone you made yourself. A repository folder copied
   from someone else carries its own git configuration.

Aim for cases that differ: at least one that crosses a module boundary, and
one that crosses repositories if that is the problem you care about.

**Exit check:** three case files, each reviewed by a second person who
confirms the answer key against the fix commit. Answer keys are now frozen.
Nobody who will adjust arms or skills has seen them.

## Phase 3: ceiling check by hand (thirty minutes per tool per case)

Before spending agent runs, find out whether the tool could know the answer
at all.

```sh
python3 -m codeintel_eval run arms/codegraph.json ~/eval-cases/case1.json \
    --runs 1 --only codegraph-as-shipped --keep-snapshots --out ~/eval-out/ceiling
```

The results file names the kept snapshot folder (`snapshot` under the arm).
In it, ask the tool's own command line who uses the thing the change
touched. For CodeGraph, with `SHARED_THING` being a function the diff calls
or changes:

```sh
cd <kept snapshot folder>
CG=<this repository>/vendor/node_modules/.bin/codegraph
env -i PATH="$PATH" HOME=/tmp/cg-home CODEGRAPH_TELEMETRY=0 DO_NOT_TRACK=1 "$CG" callers SHARED_THING
env -i PATH="$PATH" HOME=/tmp/cg-home CODEGRAPH_TELEMETRY=0 DO_NOT_TRACK=1 "$CG" explore "what uses SHARED_THING"
```

`callers` shows what the index holds. `explore` is what the agent sees by
default. Record three answers per case:

1. Does the index contain the answer location?
2. Does the tool's agent-facing interface return it for a reasonable query?
3. In the one run, did the agent call the tool?

Delete the kept snapshot folder afterwards.

**Exit check:** a three-row table per tool. If the answer to question 1 is
no on every case, stop here for that tool: no agent can retrieve what the
index does not hold. Report that as the result.

## Phase 4: the runs (one to two hours, unattended)

```sh
python3 -m codeintel_eval preflight
python3 -m codeintel_eval run arms/codegraph.json \
    ~/eval-cases/case1.json ~/eval-cases/case2.json ~/eval-cases/case3.json \
    --runs 10 --out ~/eval-out/main
```

For CodeGraph on three cases this is 120 runs.

- Do not change arms, skills, the prompt, the model or the tool version once
  this starts. If something must change, discard the results and start the
  phase again.
- If runs were excluded and an arm has fewer than 8 valid runs, run the same
  command again. Results from identical setups are pooled by `report`. An
  arm that keeps losing more than a fifth of its runs is not judged: find
  out why before running more.
- Keep the agent CLI at one version for the whole phase. The version is
  stored in each results file.

**Exit check:** `report` prints GO or STOP for every tool arm, not
INCOMPLETE.

## Phase 5: readout (half a day)

```sh
python3 -m codeintel_eval report '~/eval-out/main/**/results.json' > readout.md
```

Write one page around that table:

1. The verdict per tool, in the words of the plan: dig further, or good
   experiment and stop.
2. For each tool arm, the share of runs in which the agent used the tool. A
   tool the agent never calls is an adoption finding, not a quality finding.
3. The ceiling table from phase 3.
4. Cost and time per run, and index build time.
5. Every excluded run and why. Every "near miss" the report listed, checked
   by hand.
6. The limits: three cases, one language per case, one harness.

Read at least two transcripts per arm before sending. Look for an arm that
caught the defect for a wrong reason.

**Exit check:** the approver has the readout and the decision.

## Phase 6: only after a GO

- **Second harness.** Repeat phases 1, 4 and 5 under the other agent CLI
  your teams use. See `docs/HARNESSES.md` first: an agent that cannot be
  confined to the workspace runs in a container or not at all. Report its
  verdict as a separate line.
- **More cases, other languages.** A GO on three cases in one language earns
  a larger sample. It does not earn a rollout.
- **Other tools, including ones that need a purchase or a vendor
  agreement.** Add an arms file per tool. Each passes the phase 0 gates
  first.

## Cleaning up

- Remove kept snapshots and the temporary demo folder.
- Archive the output folder where source code is allowed to live, or delete
  it. Do not attach transcripts to tickets or chat.
- Record the tool version, agent CLI version, model and the commit of this
  repository used, next to the readout.
