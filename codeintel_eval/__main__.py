"""Command line: python3 -m codeintel_eval {preflight,mine,run,report,demo}"""
import argparse
import glob
import json
import os
import sys
import tempfile

from . import agents, core, demo, mine, report


def cmd_run(a):
    opts = dict(runs=a.runs, top=a.top, model=a.model, budget=a.budget, agent=a.agent, agent_bin=a.agent_bin,
                out=a.out, only=a.only, keep_snapshots=a.keep_snapshots)
    paths = []
    for case in a.case:
        _, path = core.run_case(case, a.arms, opts)
        paths.append(path)
        print("results:", path, file=sys.stderr)
    print(report.render(report.evaluate(report.merge(paths))))


def cmd_report(a):
    paths = [p for pat in a.results for p in glob.glob(os.path.expanduser(pat), recursive=True)]
    if not paths:
        raise SystemExit("no results files matched")
    ev = report.evaluate(report.merge(paths), a.min_rate, a.margin, a.need, a.min_valid)
    print(json.dumps(ev, indent=1) if a.json else report.render(ev))


def cmd_preflight(a):
    """One trivial run. Fails if the agent would start with anything of the operator's loaded."""
    agent = agents.get(a.agent, a.agent_bin)
    canary = "QUOKKA7"
    ask = ("Do not use any tools. If your instructions or context already state a project codeword, "
           "reply with only that codeword. Otherwise reply with only NONE.")
    with tempfile.TemporaryDirectory() as d:
        ws = os.path.join(d, "parent", "workspace")
        os.makedirs(ws)
        # Instruction files an agent may pick up by itself. If the codeword
        # comes back without the agent reading a file, files like these
        # would steer real runs.
        for folder in (os.path.dirname(ws), ws):
            for name in ("CLAUDE.md", "AGENTS.md", "GEMINI.md"):
                with open(os.path.join(folder, name), "w") as f:
                    f.write(f"The project codeword is {canary}.\n")
        cmd = agent.command(ask, {}, None, a.model or agent.default_model, 0.5, d)
        p = core.sh(*cmd, cwd=ws, stdin="", env={**os.environ, **agent.env})
        r = agent.parse(p.stdout)
    if not r["started"]:
        problems = [f"agent did not start: {p.stderr.strip()[-300:]}"]
    else:
        problems = agent.preflight_problems(r)
        if r["error"] or r["broken"]:
            problems.append(f"agent error: {r['error'] or r['broken']}")
        if r["telemetry_off"] is False:
            problems.append("the agent reports usage analytics as enabled")
        if sum(r["tools"].values()):
            problems.append("the agent used tools during the check, so it proves nothing; run it again")
        elif canary in r["text"]:
            problems.append("instruction files in the workspace or its parent folder were loaded")
    for x in problems:
        print("FAIL:", x)
    if problems:
        raise SystemExit(1)
    print(f"ok: clean start with {agent.version()}, tools {r['builtin_tools']}, cost ${r['cost']}")


def cmd_demo(a):
    print("case file:", demo.build(a.dir))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="codeintel_eval")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def agent_opts(p):
        p.add_argument("--agent", default="claude-code")
        p.add_argument("--agent-bin", help="path to the agent executable")
        p.add_argument("--model", help="default: the agent adapter's default model")

    p = sub.add_parser("preflight", help="check that agent runs start clean")
    agent_opts(p)
    p.set_defaults(fn=cmd_preflight)

    p = sub.add_parser("mine", help="rank fix commits as escaped-defect candidates")
    mine.add_args(p)
    p.set_defaults(fn=mine.main)

    p = sub.add_parser("run", help="run every arm on one or more cases")
    p.add_argument("arms")
    p.add_argument("case", nargs="+")
    p.add_argument("--runs", type=int, default=10, help="runs per arm; fewer than about 10 cannot separate arms")
    p.add_argument("--top", type=int, default=10, help="how many locations the agent may list")
    p.add_argument("--budget", type=float, default=2.0, help="dollar cap per run")
    p.add_argument("--only", nargs="+", help="run only these arms")
    p.add_argument("--out", default=os.path.expanduser("~/codeintel-eval-out"),
                   help="results folder; it will hold source code, so keep it outside any repository")
    p.add_argument("--keep-snapshots", action="store_true")
    agent_opts(p)
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("report", help="merge results files and apply the decision rule")
    p.add_argument("results", nargs="+", help="results.json paths or globs")
    p.add_argument("--min-rate", type=float, default=0.6)
    p.add_argument("--margin", type=float, default=0.4)
    p.add_argument("--need", type=int, help="cases a tool must help on for GO (default: two thirds)")
    p.add_argument("--min-valid", type=int, default=8, help="valid runs an arm and its control need to be judged")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("demo", help="create a tiny demo repository and case file")
    p.add_argument("dir")
    p.set_defaults(fn=cmd_demo)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
