"""Merge results across runs and cases, and apply the decision rule.

The rule is fixed before anything runs:

- On one case, a tool arm HELPS when it catches the defect in at least
  `min_rate` of its valid runs AND beats its control arm's catch rate by at
  least `margin`. The control is the arm named in the arm's `control` field,
  or `baseline`.
- Across cases, a tool arm is worth digging into (GO) when it helps on at
  least `need` of the cases. Otherwise STOP, or INCOMPLETE when some case
  could not be judged.
- A tool arm whose agent called the tool in fewer than half its runs is
  flagged: it mostly measured the agent without the tool.
- A run where the agent gave no answer or ran out of budget is a miss. Only
  runs that say nothing about the arm (the agent or tool server did not
  start, the run failed for a reason other than a cap, operator
  configuration was loaded, a path outside the snapshot was named) are left
  out. An arm or control with fewer than `min_valid` runs
  left, or with more than a fifth of its runs left out, is not judged.
- Results are only merged when they share the agent, model, answer key and
  arm configuration. Compare arms within one agent, never across agents.
"""
import hashlib
import json
import math
import statistics


def merge(paths):
    """{case_id: {arm: {'runs': [...], 'control': ..., 'has_tool': ..., 'index_s': ...}}}

    Each file is read once. Files that disagree on what was measured are refused.
    """
    cases, seen, setup = {}, set(), None
    for p in paths:
        with open(p, "rb") as f:
            raw = f.read()
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen:
            continue  # the same file again, or a copy of it
        seen.add(digest)
        d = json.loads(raw)
        this = (d.get("agent"), d.get("agent_version"), d.get("model"), d.get("top"), d.get("budget"))
        if setup is not None and this != setup[0]:
            raise SystemExit(f"{p} used agent, version, model, top, budget = {this} but {setup[1]} used {setup[0]}. "
                             "Report one agent and model at a time.")
        setup = setup or (this, p)
        case = cases.setdefault(d["case_id"], dict(key=d.get("answer_key"), arms={}))
        if case["key"] != d.get("answer_key"):
            raise SystemExit(f"{p}: case {d['case_id']} has a different answer key than an earlier file")
        for arm, a in d["arms"].items():
            slot = case["arms"].setdefault(arm, dict(runs=[], control=a.get("control"), has_tool=a.get("has_tool"),
                                                     index_s=a.get("index_s"), config=a.get("config")))
            if slot["config"] != a.get("config"):
                raise SystemExit(f"{p}: arm {arm} was configured differently than in an earlier file")
            slot["runs"] += a["runs"]
    return {cid: c["arms"] for cid, c in cases.items()}


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def arm_stats(a):
    ok = [r for r in a["runs"] if not r["void"]]
    caught = sum(1 for r in ok if r["caught"])
    used = sum(1 for r in ok if r["tool_calls"])
    return dict(valid=len(ok), total=len(a["runs"]), caught=caught,
                rate=caught / len(ok) if ok else None,
                used=used, unused=bool(a["has_tool"] and ok and used * 2 < len(ok)),
                cost=med([r["cost"] for r in ok]), tokens=med([r["tokens"] for r in ok]),
                time=med([r["wall_s"] for r in ok]), index_s=a["index_s"],
                near=sorted({n for r in ok for n in r.get("near_miss", [])}),
                excluded=[f"run {r['run']}: {r['void']}" for r in a["runs"] if r["void"]],
                failed=[f"run {r['run']}: {r['error']}" for r in ok if r["error"]])


def helps(stats, control_stats, min_rate, margin, min_valid):
    if control_stats is None:
        return None
    for s in (stats, control_stats):
        # too few runs, or so many left out that the rest are a filtered sample
        if s["valid"] < min_valid or s["valid"] < 0.8 * s["total"]:
            return None
    return stats["rate"] >= min_rate and stats["rate"] - control_stats["rate"] >= margin


def evaluate(cases, min_rate=0.6, margin=0.4, need=None, min_valid=8):
    """Per-case stats and verdicts, and the overall verdict per tool arm."""
    need = need or max(1, math.ceil(len(cases) * 2 / 3))
    per_case, tally = {}, {}
    for cid, arms in sorted(cases.items()):
        stats = {name: arm_stats(a) for name, a in arms.items()}
        for name, a in arms.items():
            if not a["has_tool"]:
                continue
            control = a["control"] or "baseline"
            stats[name]["control"] = control
            stats[name]["helps"] = helps(stats[name], stats.get(control), min_rate, margin, min_valid)
            t = tally.setdefault(name, dict(helped=0, judged=0, unused=0))
            t["judged"] += stats[name]["helps"] is not None
            t["helped"] += bool(stats[name]["helps"])
            t["unused"] += stats[name]["unused"]
        per_case[cid] = stats
    # A STOP needs every case judged. Otherwise the honest answer is that the runs are not enough yet.
    overall = {name: dict(t, verdict="GO" if t["helped"] >= need else "STOP" if t["judged"] == len(cases) else "INCOMPLETE")
               for name, t in tally.items()}
    return dict(per_case=per_case, overall=overall, need=need, n_cases=len(cases), min_rate=min_rate, margin=margin, min_valid=min_valid)


def fmt(x, spec):
    return "n/a" if x is None else format(x, spec)


def render(ev):
    out = ["# Code intelligence evaluation", "",
           f"Rule: a tool arm helps on a case when it catches in at least {ev['min_rate']:.0%} of valid runs and beats "
           f"its control by at least {ev['margin'] * 100:.0f} points. GO needs help on {ev['need']} of {ev['n_cases']} case(s). "
           f"An arm is judged only when it and its control each have at least {ev['min_valid']} valid runs "
           "and no more than a fifth of their runs left out.", ""]
    if ev["n_cases"] < 3:
        out += ["Fewer than 3 cases: treat any verdict as a direction, not a measurement.", ""]
    if ev["overall"]:
        out += ["| Tool arm | Cases helped | Verdict | Note |", "|---|---|---|---|"]
        for name, t in sorted(ev["overall"].items()):
            note = f"agent rarely called the tool on {t['unused']} case(s)" if t["unused"] else ""
            out.append(f"| {name} | {t['helped']} of {t['judged']} | {t['verdict']} | {note} |")
        out.append("")
    for cid, stats in ev["per_case"].items():
        out += [f"## {cid}", "",
                "| Arm | Valid runs | Caught | Runs using the tool | Tokens (median) | Cost (median) | Time s (median) | Index s | Helps |",
                "|---|---|---|---|---|---|---|---|---|"]
        for name, s in stats.items():
            used = f"{s['used']} of {s['valid']}" if "helps" in s else "n/a"
            verdict = {True: "yes", False: "no", None: "not judged: too few valid runs, too many left out, or no control"}[s["helps"]] + f" (vs {s['control']})" if "helps" in s else ""
            out.append(f"| {name} | {s['valid']} of {s['total']} | {s['caught']} of {s['valid']} | {used} | "
                       f"{fmt(s['tokens'], ',.0f')} | ${fmt(s['cost'], '.2f')} | {fmt(s['time'], '.1f')} | "
                       f"{fmt(s['index_s'], '.1f')} | {verdict} |")
        notes = []
        for name, s in stats.items():
            notes += [f"- {name}: excluded {x}" for x in s["excluded"]]
            notes += [f"- {name}: counted as a miss, {x}" for x in s["failed"]]
            if s["near"]:
                notes.append(f"- {name}: answer text names {', '.join(s['near'])} without a scored match. Check by hand.")
            if s["unused"]:
                notes.append(f"- {name}: the agent called the tool in {s['used']} of {s['valid']} runs. This arm mostly measured the agent alone.")
        out += ["", *notes, ""] if notes else [""]
    return "\n".join(out)
