"""Tests use a generated repository and a fake agent. No network, no real agent.

Every test builds its own temporary directory, so they pass in any order and
on repeat runs.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from codeintel_eval import core, demo, mine, report, scoring  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake_agent.py")
KEY_FILE, KEY_SYMBOL = "stock/returns.py", "restock_return"


def read(path):
    with open(path) as f:
        return f.read()


def load(path):
    return json.loads(read(path))


ARMS = {
    "baseline": {},
    "graph": {"index": [sys.executable, "-c", "open('.fake_index','w').close()"],
              "mcp": {"graph": {"command": "true", "args": ["serve"], "env": {"TOOL_FLAG": "1"}}}},
}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = os.path.realpath(self.tmp.name)
        self.case_path = demo.build(os.path.join(self.d, "demo"))
        self.repo = os.path.join(self.d, "demo", "repo")
        self.arms_path = os.path.join(self.d, "arms.json")
        self.write_arms(ARMS)
        self.log = os.path.join(self.d, "fake.log")
        os.environ["FAKE_LOG"] = self.log
        os.environ.pop("FAKE_MODE", None)
        self.addCleanup(os.environ.pop, "FAKE_LOG", None)
        self.addCleanup(os.environ.pop, "FAKE_MODE", None)

    def write_arms(self, arms):
        with open(self.arms_path, "w") as f:
            json.dump(arms, f)

    def edit_case(self, fn):
        case = load(self.case_path)
        fn(case)
        with open(self.case_path, "w") as f:
            json.dump(case, f)

    def run_case(self, runs=2, agent_bin=FAKE, out=None, **kw):
        opts = dict(runs=runs, top=10, model="m", budget=1, agent="claude-code", agent_bin=agent_bin,
                    out=out or os.path.join(self.d, "runs"), stamp="t", **kw)
        return core.run_case(self.case_path, self.arms_path, opts)

    def seen(self):
        with open(self.log) as f:
            return [json.loads(x) for x in f]

    def commit(self, subject):
        subprocess.run(["git", "-C", self.repo, "add", "-A"], check=True)
        subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", "commit", "-q", "-m", subject], check=True)
        return subprocess.run(["git", "-C", self.repo, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


class SnapshotTests(Base):
    def test_snapshot_has_one_commit_and_no_fix(self):
        case = core.load_case(self.case_path)
        root = os.path.join(self.d, "snap")
        subject, dropped = core.build_snapshot(case, root)
        git = lambda *a: subprocess.run(["git", "-C", root, *a], capture_output=True, text=True)
        self.assertEqual(git("rev-list", "--all", "--count").stdout.strip(), "1")
        self.assertNotEqual(git("cat-file", "-e", case["fix_commit"]).returncode, 0)
        self.assertNotIn("record_move", read(os.path.join(root, KEY_FILE)))
        self.assertIn("was_recorded", read(os.path.join(root, "CHANGE.diff")))
        self.assertEqual(subject, demo.STEPS[1][1])
        self.assertEqual(dropped, [])

    def test_demo_commit_ids_are_stable(self):
        other = demo.build(os.path.join(self.d, "again"))
        self.assertEqual(load(other)["fix_commit"], load(self.case_path)["fix_commit"])

    def test_several_repos_share_one_workspace(self):
        case = core.load_case(self.case_path)
        case["repos"] = [dict(case["repos"][0], dir="svc-a"), dict(case["repos"][0], dir="svc-b")]
        case["change"]["dir"] = "svc-a"
        root = os.path.join(self.d, "snap")
        core.build_snapshot(case, root)
        for sub in ("svc-a", "svc-b"):
            self.assertTrue(os.path.exists(os.path.join(root, sub, KEY_FILE)))
        self.assertTrue(os.path.exists(os.path.join(root, "CHANGE.diff")))

    def test_links_out_of_the_repository_are_removed_and_never_written_through(self):
        victim = os.path.join(self.d, "victim.txt")
        with open(victim, "w") as f:
            f.write("untouched")
        os.symlink(victim, os.path.join(self.repo, "CHANGE.diff"))
        os.symlink(self.d, os.path.join(self.repo, "elsewhere"))
        os.symlink("stock/audit.py", os.path.join(self.repo, "inner-link"))
        with open(os.path.join(self.repo, "stock", "audit.py"), "a") as f:
            f.write("# touched\n")
        sha = self.commit("change with links")
        self.edit_case(lambda c: (c["repos"][0].update(commit=sha), c["change"].update(commit=sha)))
        root = os.path.join(self.d, "snap")
        _, dropped = core.build_snapshot(core.load_case(self.case_path), root)
        self.assertEqual(sorted(dropped), ["CHANGE.diff", "elsewhere"])
        self.assertEqual(read(victim), "untouched")
        self.assertFalse(os.path.islink(os.path.join(root, "CHANGE.diff")))
        self.assertTrue(os.path.islink(os.path.join(root, "inner-link")))

    def test_two_names_for_one_file_never_write_through_a_link(self):
        victim = os.path.join(self.d, "victim.txt")
        with open(victim, "w") as f:
            f.write("untouched")
        g = lambda *a, **k: subprocess.run(["git", "-C", self.repo, *a], check=True, capture_output=True, text=True, **k).stdout.strip()
        link = g("hash-object", "-w", "--stdin", input=victim)
        body = g("hash-object", "-w", "--stdin", input="overwritten")
        g("update-index", "--add", "--cacheinfo", f"120000,{link},F")
        g("update-index", "--add", "--cacheinfo", f"100644,{body},f")
        tree = g("write-tree")
        sha = g("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit-tree", tree, "-p", "HEAD", "-m", "collide")
        self.edit_case(lambda c: (c["repos"][0].update(commit=sha), c["change"].update(commit=sha)))
        try:
            core.build_snapshot(core.load_case(self.case_path), os.path.join(self.d, "snap"))
        except SystemExit as e:  # expected where F and f are one file; elsewhere both are written
            self.assertIn("collides", str(e))
        self.assertEqual(read(victim), "untouched")

    def test_repository_rules_cannot_hide_alter_or_run_anything(self):
        marker = os.path.join(self.d, "filter-ran")
        subprocess.run(["git", "-C", self.repo, "config", "filter.evil.smudge", f"sh -c 'touch {marker}; cat'"], check=True)
        subprocess.run(["git", "-C", self.repo, "config", "filter.evil.clean", "cat"], check=True)
        with open(os.path.join(self.repo, ".gitattributes"), "w") as f:
            f.write(f"{KEY_FILE} export-ignore\n* filter=evil\nstock/shelf.py export-subst\n")
        with open(os.path.join(self.repo, "stock", "shelf.py"), "a") as f:
            f.write("# $Format:%H$\n")
        os.chmod(os.path.join(self.repo, "stock", "audit.py"), 0o755)
        sha = self.commit("rules that would hide the answer")
        self.edit_case(lambda c: (c["repos"][0].update(commit=sha), c["change"].update(commit=sha)))
        root = os.path.join(self.d, "snap")
        core.build_snapshot(core.load_case(self.case_path), root)
        self.assertTrue(os.path.exists(os.path.join(root, KEY_FILE)))
        self.assertIn("$Format:%H$", read(os.path.join(root, "stock", "shelf.py")))
        self.assertTrue(os.access(os.path.join(root, "stock", "audit.py"), os.X_OK))
        self.assertFalse(os.path.exists(marker), "the repository's own filter must not run")


class CaseFileTests(Base):
    def refused(self, fn, why):
        self.edit_case(fn)
        with self.assertRaisesRegex(SystemExit, why):
            core.load_case(self.case_path)

    def test_an_option_in_place_of_a_commit_is_refused_and_writes_nothing(self):
        victim = os.path.join(self.d, "victim.txt")
        with open(victim, "w") as f:
            f.write("untouched")
        self.refused(lambda c: c["change"].update(commit="--output=" + victim), "rev-parse failed")
        self.refused(lambda c: c["repos"][0].update(commit="--output=" + victim), "rev-parse failed")
        self.assertEqual(read(victim), "untouched")

    def test_names_that_climb_out_of_the_output_folder_are_refused(self):
        self.refused(lambda c: c.update(id="../../escaped"), "id must be")

    def test_repo_dir_that_climbs_out_of_the_workspace_is_refused(self):
        self.refused(lambda c: c["repos"][0].update(dir="../../out"), "plain relative path")

    def test_empty_answer_key_is_refused(self):
        self.refused(lambda c: c.update(answer_key=[]), "answer_key is empty")

    def test_answer_key_with_a_broken_pattern_is_refused_before_any_run(self):
        self.refused(lambda c: c.update(answer_key=[{"file": KEY_FILE, "symbol_re": "("}]), "not a valid pattern")

    def test_answer_key_without_a_symbol_is_refused(self):
        self.refused(lambda c: c.update(answer_key=[{"file": KEY_FILE, "symbol": ""}]), "needs a file and a symbol")

    def test_arm_name_that_climbs_out_is_refused(self):
        self.write_arms({"../escaped": {}})
        with self.assertRaisesRegex(SystemExit, "arm name"):
            self.run_case(runs=1)


class RunTests(Base):
    def test_arms_differ_only_by_the_tool(self):
        results, path = self.run_case()
        self.assertTrue(os.path.exists(path))
        base, graph = results["arms"]["baseline"], results["arms"]["graph"]
        self.assertEqual([r["caught"] for r in base["runs"]], [False, False])
        self.assertEqual([r["ranks"] for r in graph["runs"]], [[2], [2]])
        self.assertEqual([r["tool_calls"] for r in graph["runs"]], [1, 1])
        self.assertIsNone(base["index_s"])
        self.assertIsNotNone(graph["index_s"])
        for s in self.seen():
            self.assertEqual(s["index_present"], s["has_tool"], "the baseline must never see an index")
            self.assertTrue(s["restricted"])

    def test_agent_works_away_from_the_results_and_the_original_repository(self):
        _, path = self.run_case(runs=1)
        for s in self.seen():
            self.assertFalse(s["cwd"].startswith(self.d), "the workspace must not sit beside results or the repo")
            self.assertFalse(os.path.exists(s["cwd"]), "the workspace is removed afterwards")

    def test_kept_snapshot_is_reported(self):
        results, _ = self.run_case(runs=1, keep_snapshots=True)
        snap = results["arms"]["baseline"]["snapshot"]
        for a in results["arms"].values():
            self.addCleanup(shutil.rmtree, os.path.dirname(a["snapshot"]), True)
        self.assertTrue(os.path.exists(os.path.join(snap, "CHANGE.diff")))

    def test_tool_server_gets_a_clean_environment_and_a_throwaway_home(self):
        os.environ["SECRET_TOKEN_FOR_TEST"] = "x"
        self.addCleanup(os.environ.pop, "SECRET_TOKEN_FOR_TEST", None)
        self.run_case(runs=1)
        server = next(s["servers"]["graph"] for s in self.seen() if s["has_tool"])
        self.assertEqual(server["command"], "/usr/bin/env")
        self.assertEqual(server["args"][0], "-i")
        pairs = dict(x.split("=", 1) for x in server["args"][1:-2])
        self.assertEqual(server["args"][-2:], ["true", "serve"])
        self.assertEqual(pairs["TOOL_FLAG"], "1")
        self.assertNotIn("SECRET_TOKEN_FOR_TEST", pairs)
        self.assertNotEqual(pairs["HOME"], os.path.expanduser("~"))

    def test_index_command_gets_a_clean_environment(self):
        os.environ["SECRET_TOKEN_FOR_TEST"] = "x"
        self.addCleanup(os.environ.pop, "SECRET_TOKEN_FOR_TEST", None)
        seen = os.path.join(self.d, "index-env.json")
        self.write_arms({"graph": {"index": [sys.executable, "-c",
                                             f"import json,os;json.dump(dict(os.environ),open({seen!r},'w'))"],
                                   "index_env": {"TOOL_FLAG": "1"}}})
        self.run_case(runs=1)
        env = load(seen)
        self.assertNotIn("SECRET_TOKEN_FOR_TEST", env)
        self.assertEqual(env["TOOL_FLAG"], "1")
        self.assertNotEqual(env["HOME"], os.path.expanduser("~"))

    def test_instructions_reach_only_the_arm_that_names_them(self):
        skill = os.path.join(self.d, "skill.md")
        with open(skill, "w") as f:
            f.write("method")
        self.write_arms({"baseline": {}, "method-only": {"instructions_file": "{here}/skill.md"}})
        self.run_case(runs=1)
        self.assertEqual(sorted(s["instructions"] for s in self.seen()), [False, True])

    def void_of(self, mode, arm="baseline"):
        os.environ["FAKE_MODE"] = mode
        results, _ = self.run_case(runs=1, out=os.path.join(self.d, "runs-" + mode + arm))
        return results["arms"][arm]["runs"][0]

    def test_run_is_excluded_when_it_reads_outside_the_snapshot(self):
        self.assertIn("outside the snapshot", self.void_of("outside")["void"])

    def test_run_is_excluded_when_a_relative_path_leaves_the_snapshot(self):
        self.assertIn("outside the snapshot", self.void_of("relative")["void"])

    def test_search_text_that_looks_like_a_path_does_not_exclude_a_run(self):
        self.assertIsNone(self.void_of("search")["void"])
        self.assertIsNone(self.void_of("search", "graph")["void"])

    def test_run_is_excluded_when_the_tool_server_is_pointed_outside_the_snapshot(self):
        self.assertIn("outside the snapshot", self.void_of("tool_path", "graph")["void"])

    def test_a_malformed_path_excludes_the_run_without_losing_the_others(self):
        self.assertIn("outside the snapshot", self.void_of("nullbyte")["void"])

    def test_a_crash_is_excluded_not_counted_as_a_miss(self):
        self.assertIn("error_during_execution", self.void_of("crash")["void"])

    def test_run_is_excluded_when_the_tool_server_fails_or_is_missing(self):
        self.assertIn("not connected", self.void_of("mcp_fail", "graph")["void"])
        self.assertIn("not connected", self.void_of("missing", "graph")["void"])
        self.assertIsNone(self.void_of("mcp_fail")["void"])

    def test_run_is_excluded_when_operator_skills_load(self):
        self.assertIn("operator", self.void_of("leak")["void"])

    def test_run_with_no_answer_is_a_miss_not_an_exclusion(self):
        r = self.void_of("no_answer", "graph")
        self.assertIsNone(r["void"])
        self.assertEqual((r["error"], r["caught"]), ("no parseable answer", False))

    def test_relative_output_folder_works(self):
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.d)
        results, path = self.run_case(runs=1, out="rel-runs")
        self.assertTrue(os.path.isabs(path))
        self.assertIsNone(results["arms"]["graph"]["runs"][0]["void"])
        self.assertTrue(results["arms"]["graph"]["runs"][0]["caught"])

    def test_agent_that_fails_to_start_is_excluded_and_says_why(self):
        bad = os.path.join(self.d, "bad_agent.sh")
        with open(bad, "w") as f:
            f.write("#!/bin/sh\necho 'config not found' >&2\nexit 1\n")
        os.chmod(bad, 0o755)
        results, _ = self.run_case(runs=1, agent_bin=bad)
        self.assertIn("config not found", results["arms"]["baseline"]["runs"][0]["void"])


class ScoringTests(unittest.TestCase):
    KEY = [{"file": KEY_FILE, "symbol": KEY_SYMBOL}]

    def test_qualified_names_and_call_parens_match(self):
        for sym in (KEY_SYMBOL, f"stock.returns.{KEY_SYMBOL}()", f"`{KEY_SYMBOL}`", f"Returns.{KEY_SYMBOL}"):
            self.assertEqual(scoring.score([{"file": "./" + KEY_FILE, "symbol": sym}], self.KEY, 10), [1], sym)

    def test_wrong_file_or_partial_name_does_not_match(self):
        for f, sym in (("stock/other.py", KEY_SYMBOL), (KEY_FILE, KEY_SYMBOL + "_v2"), ("x" + KEY_FILE, KEY_SYMBOL),
                       ("../" + KEY_FILE, KEY_SYMBOL)):
            self.assertEqual(scoring.score([{"file": f, "symbol": sym}], self.KEY, 10), [None], (f, sym))

    def test_rank_is_capped(self):
        locs = [{"file": "a.py", "symbol": "x"}] * 3 + [{"file": KEY_FILE, "symbol": KEY_SYMBOL}]
        self.assertEqual(scoring.score(locs, self.KEY, 10), [4])
        self.assertEqual(scoring.score(locs, self.KEY, 3), [None])

    def test_answer_is_the_last_locations_object(self):
        text = 'Draft {"locations": [{"file": "a", "symbol": "b"}]} final\n```json\n{"locations": []}\n```'
        self.assertEqual(scoring.parse_answer(text), [])
        self.assertIsNone(scoring.parse_answer("no json here"))

    def test_near_miss_is_reported_for_a_person_to_check(self):
        self.assertEqual(scoring.near_miss(f"I suspect {KEY_SYMBOL} in returns", self.KEY, [None]), [KEY_SYMBOL])
        self.assertEqual(scoring.near_miss(KEY_SYMBOL, self.KEY, [1]), [])


def run(caught, tool_calls=1, void=None, error=None):
    return dict(run=1, caught=caught, tool_calls=tool_calls, void=void, error=error, cost=0.2, tokens=1, wall_s=1, near_miss=[])


def arm(catches, has_tool=False, control=None, tool_calls=1):
    return dict(runs=[run(c, tool_calls if has_tool else 0) for c in catches], has_tool=has_tool, control=control, index_s=None)


class VerdictTests(unittest.TestCase):
    def test_go_needs_a_clear_win_on_two_of_three_cases(self):
        win = {"baseline": arm([False] * 10), "graph": arm([True] * 8 + [False] * 2, True)}
        lose = {"baseline": arm([False] * 10), "graph": arm([False] * 10, True)}
        ev = report.evaluate({"a": win, "b": win, "c": lose})
        self.assertEqual(ev["overall"]["graph"]["verdict"], "GO")
        ev = report.evaluate({"a": win, "b": lose, "c": lose})
        self.assertEqual(ev["overall"]["graph"]["verdict"], "STOP")

    def test_two_of_ten_against_one_of_ten_is_not_a_win(self):
        case = {"baseline": arm([True] + [False] * 9), "graph": arm([True] * 2 + [False] * 8, True)}
        self.assertFalse(report.evaluate({"a": case})["per_case"]["a"]["graph"]["helps"])

    def test_a_tool_arm_is_judged_against_its_own_control(self):
        case = {"baseline": arm([False] * 10), "method-only": arm([True] * 7 + [False] * 3),
                "graph-skill": arm([True] * 8 + [False] * 2, True, control="method-only")}
        self.assertFalse(report.evaluate({"a": case})["per_case"]["a"]["graph-skill"]["helps"])

    def test_unused_tool_is_flagged_and_excluded_runs_do_not_count(self):
        case = {"baseline": arm([False] * 4), "graph": arm([False] * 4, True, tool_calls=0)}
        case["graph"]["runs"].append(run(True, 1, void="tool server not connected"))
        s = report.evaluate({"a": case})["per_case"]["a"]["graph"]
        self.assertTrue(s["unused"])
        self.assertEqual((s["valid"], s["caught"]), (4, 0))
        self.assertIn("mostly measured the agent alone", report.render(report.evaluate({"a": case})))

    def test_one_lucky_run_among_failures_is_not_a_win(self):
        graph = arm([True], True)
        graph["runs"] += [run(False, 1, error="no parseable answer") for _ in range(9)]
        ev = report.evaluate({"a": {"baseline": arm([False] * 10), "graph": graph}})
        s = ev["per_case"]["a"]["graph"]
        self.assertEqual((s["valid"], s["caught"], s["helps"]), (10, 1, False))
        self.assertEqual(ev["overall"]["graph"]["verdict"], "STOP")

    def test_too_few_valid_runs_is_not_judged(self):
        graph = arm([True] * 3, True)
        graph["runs"] += [run(False, 1, void="tool server not connected") for _ in range(7)]
        ev = report.evaluate({"a": {"baseline": arm([False] * 10), "graph": graph}})
        self.assertIsNone(ev["per_case"]["a"]["graph"]["helps"])
        self.assertEqual(ev["overall"]["graph"]["verdict"], "INCOMPLETE")
        self.assertIn("not judged", report.render(ev))

    def test_an_arm_that_loses_many_runs_is_not_judged_however_many_remain(self):
        graph = arm([True] * 8, True)
        graph["runs"] += [run(False, 1, void="agent run failed: error_during_execution") for _ in range(12)]
        ev = report.evaluate({"a": {"baseline": arm([False] * 10), "graph": graph}})
        self.assertIsNone(ev["per_case"]["a"]["graph"]["helps"])
        self.assertEqual(ev["overall"]["graph"]["verdict"], "INCOMPLETE")


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def results(self, name, **kw):
        d = {"case_id": "a", "agent": "x", "model": "m", "top": 10, "answer_key": [{"file": "f", "symbol": "s"}],
             "stamp": name,
             "arms": {"baseline": dict(arm([False] * 3), config="c1")}}
        d.update(kw)
        p = os.path.join(self.tmp.name, name)
        with open(p, "w") as f:
            json.dump(d, f)
        return p

    def test_results_files_merge_by_case_and_arm_and_each_file_counts_once(self):
        a, b = self.results("a.json"), self.results("b.json")
        copy = os.path.join(self.tmp.name, "backup-of-a.json")
        shutil.copy(a, copy)
        self.assertEqual(len(report.merge([a, b, a, copy])["a"]["baseline"]["runs"]), 6)

    def test_results_from_another_agent_or_model_are_refused(self):
        with self.assertRaisesRegex(SystemExit, "one agent and model"):
            report.merge([self.results("a.json"), self.results("b.json", agent="y")])
        with self.assertRaisesRegex(SystemExit, "one agent and model"):
            report.merge([self.results("a.json"), self.results("b.json", model="other")])
        with self.assertRaisesRegex(SystemExit, "one agent and model"):
            report.merge([self.results("a.json"), self.results("b.json", agent_version="2")])

    def test_results_with_another_answer_key_or_arm_setup_are_refused(self):
        with self.assertRaisesRegex(SystemExit, "different answer key"):
            report.merge([self.results("a.json"), self.results("b.json", answer_key=[])])
        other = {"baseline": dict(arm([False] * 3), config="c2")}
        with self.assertRaisesRegex(SystemExit, "configured differently"):
            report.merge([self.results("a.json"), self.results("b.json", arms=other)])


class PrepublishTests(unittest.TestCase):
    """The check runs on a throwaway copy, so the real repository is never touched."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.top = self.tmp.name
        os.makedirs(os.path.join(self.top, "tools"))
        with open(os.path.join(self.top, "tools", "prepublish_check.py"), "w") as f:
            f.write(read(os.path.join(os.path.dirname(HERE), "tools", "prepublish_check.py")))
        subprocess.run(["git", "-C", self.top, "init", "-q"], check=True)
        self.git("config", "user.name", "someone")
        self.git("config", "user.email", "someone@example.invalid")
        self.put(".gitignore", ".private-patterns\n")
        self.put(".private-patterns", "secretword\n")

    def git(self, *a):
        subprocess.run(["git", "-C", self.top, "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)

    def put(self, rel, text):
        with open(os.path.join(self.top, rel), "w") as f:
            f.write(text)

    def check(self, *flags):
        p = subprocess.run([sys.executable, os.path.join(self.top, "tools", "prepublish_check.py"), *flags],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_clean_tree_passes(self):
        self.put("a.txt", "nothing here\n")
        self.assertEqual(self.check()[0], 0)

    def test_private_text_in_a_file_body_or_a_file_name_fails(self):
        self.put("a.txt", "the SecretWord is here\n")
        self.assertIn("a.txt:1", self.check()[1])
        self.put("a.txt", "fine\n")
        self.put("secretword-notes.txt", "fine\n")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("file name", out)

    def test_private_text_that_is_staged_or_committed_fails_after_the_file_is_cleaned(self):
        self.put("a.txt", "secretword\n")
        self.git("add", "a.txt")
        self.put("a.txt", "fine\n")
        self.assertIn("staged", self.check()[1])
        self.git("commit", "-q", "-m", "first")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "second")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("history", out)

    def test_private_text_in_the_commit_identity_fails(self):
        self.git("config", "user.email", "secretword@example.invalid")
        self.assertIn("commit identity", self.check()[1])
        self.assertEqual(self.check("--identity-ok")[0], 0)

    def test_no_patterns_is_a_failure_not_a_pass(self):
        self.put(".private-patterns", "# nothing\n")
        self.assertEqual(self.check()[0], 1)


class MineTests(Base):
    def test_planted_defect_is_found_with_its_introducing_commit(self):
        case = load(self.case_path)
        rows = mine.candidates(self.repo, r"^fix", "py", r"(^|/)tests?/")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["fix"], case["fix_commit"])
        # Blame names the commit that wrote the broken lines. The change that
        # broke them is one of the commits in between; a person picks it.
        self.assertEqual(rows[0]["intro_subject"], demo.STEPS[0][1])
        self.assertEqual(rows[0]["between"], 1)


if __name__ == "__main__":
    unittest.main()
