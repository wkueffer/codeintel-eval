# Operator playbook

A checklist for the person running an evaluation on a workstation that has
never seen this repository. It sits on top of `docs/IMPLEMENTATION-PLAN.md`,
which holds the commands and exit checks for each phase. Read that once
first. This page says what to check before you start, what only a person may
do, where to stop, and how to hand the routine work to an agent session.

## Before you start: six checks on the workstation

Do these in order. Each one can end the exercise early, and that is a valid
result to report.

1. **Languages.** Open the tool vendor's page and confirm it indexes the
   languages your candidate repositories are written in. If it does not, stop:
   the answer is "not applicable to our code", reached at no cost.
2. **Operating system.** The runner needs macOS or Linux (`/usr/bin/env`,
   `/dev/null`, a POSIX shell). On Windows, use WSL or a Linux host.
3. **Software.** `python3`, `git`, `node` with `npm`, and the agent CLI
   (`claude --version`). The package was developed on Python 3.14 and uses
   the standard library only; if the test suite passes, your Python is new
   enough.
4. **Model access.** Find out how the CLI reaches the model at your company
   (direct, a gateway, or a cloud provider) and what the model is called
   there. You will pass it as `--model NAME` on every `run`. After the first
   demo run, open one `run1.jsonl` and confirm the last line reports a cost.
   If it does not, the cost column and the spending cap will not work: note
   that in the readout and watch spend another way.
5. **Tool install route.** `tools/setup_codegraph.sh` installs one pinned
   release with `npm` into `vendor/`. If your company's package registry
   does not carry that release, do not work around it. That is the outside
   software gate in phase 0, and the answer goes in the plan.
6. **Hold the CLI version.** Results from two CLI versions are never merged.
   Turn off automatic updates for the length of phase 4 (for Claude Code,
   set `DISABLE_AUTOUPDATER=1` in the shell that starts the runs), and
   compare `claude --version` before and after. If it changed, the runs
   before the change and after it are two separate samples.

## Rules that hold for the whole exercise

- **Do not commit or push from this workstation.** The pre-publish check
  depends on a private patterns file that only the maintainer has. Bring
  fixes back as notes.
- **Case files, answer keys and all output stay outside this repository.**
  Suggested layout: `~/eval-cases/` and `~/eval-out/`. Output holds source
  code; store it only where source code is allowed.
- **The decision rule freezes at the end of phase 0, the answer keys at the
  end of phase 2, and everything else at the start of phase 4.** After that,
  a change to an arm, a skill, the prompt, the model, the tool version or
  the CLI version means discarding results and starting phase 4 again.
- **A third-party tool can read any file your account can.** Use a
  workstation or container that holds only what the evaluation needs.
- **Every run sends source code to the model provider.** That needs the
  written approval in phase 0 before the first real case runs. The demo case
  is synthetic and needs none.

## Who does what

| Step | Person | Agent session |
|---|---|---|
| Phase 0: approvals, gates table, sign-off | Does all of it | May fill in the template from vendor pages for you to check |
| Phase 1: setup, tests, preflight, demo | Reads the vendor instructions file and one transcript | Runs the commands, reports each exit check |
| Phase 2: choose cases | Picks the defects, names the three commits, writes and freezes the answer keys; a second person confirms each key | May run `mine` and list candidates. Does not write answer keys |
| Phase 3: ceiling check | Reads the three answers per case | Runs the commands, fills the table |
| Phase 4: runs | Starts it, leaves it alone | Runs the commands, reports excluded runs. Changes nothing |
| Phase 5: readout | Reads two transcripts per arm, writes the verdict in their own words | Produces the report table, lists excluded runs and near misses |

## Stop points

Stop and report, without running further, when:

- a phase 0 gate fails (language, license, where code goes, install route)
- `preflight` does not print `ok`
- the demo shows a tool arm whose server did not connect
- phase 3 shows the index does not hold the answer on any case
- an arm keeps losing more than a fifth of its runs
- the report still says INCOMPLETE after a second pass of phase 4

Note on the demo: every arm catches the demo defect, so its report says the
tool does not help (or INCOMPLETE at three runs). That is expected. The demo
proves the plumbing, nothing about the tool.

## Handing the routine work to an agent session

Start a session in the cloned repository and paste the text below. Fill in
the two bracketed values first.

```text
You are helping me run an evaluation with the repository in this folder.
Read README.md, docs/IMPLEMENTATION-PLAN.md, docs/PLAYBOOK.md and
docs/HARNESSES.md before doing anything.

Start at: [phase number]. The model name to pass as --model is: [name].

Rules:
1. Follow docs/IMPLEMENTATION-PLAN.md one phase at a time. At the end of
   each phase, show me its exit check and the evidence, then wait for me
   before starting the next phase.
2. Do not edit anything under arms/, skills/ or codeintel_eval/. If a
   command fails, show me the error and your diagnosis. Do not patch the
   runner to get past it.
3. Do not write or change a case file's answer key, and do not choose
   cases. You may run the mine command and list candidates for me.
4. Do not commit, push, or install anything outside this folder's vendor/
   directory.
5. Keep case files in ~/eval-cases and output in ~/eval-out, never inside
   this folder.
6. Do not run a real case until I confirm that the phase 0 approvals are
   signed. The demo case is fine at any time.
7. Never relax a threshold (--min-rate, --margin, --need, --min-valid) to
   turn INCOMPLETE into a verdict. If a verdict is INCOMPLETE, tell me why
   and what more runs it needs.
8. If anything on the stop list in docs/PLAYBOOK.md happens, stop and tell
   me.
9. Keep a running log in ~/eval-out/LOG.md: date, command, result, and
   anything you had to work around. I will take notes from it back to the
   maintainer.

Begin by running the six workstation checks in docs/PLAYBOOK.md that a
command can answer, and tell me which ones I have to answer myself.
```

## What to bring back

- The readout (it stays where your company keeps such documents).
- From `~/eval-out/LOG.md`: anything that failed, was unclear, or needed a
  workaround, as plain notes with no code, names or paths from work.
- The versions used: tool, agent CLI, model, and the commit of this
  repository.
