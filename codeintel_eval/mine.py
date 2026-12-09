"""Rank a repository's fix commits as escaped-defect candidates.

For each fix commit, blame the lines it replaced (at its parent) to find the
commit that introduced them. A candidate is interesting when other commits
landed in between, and when the fix touched a file the introducing commit
never touched: the original change broke something its author was not
looking at. Read-only against the repository.

Most "fix" commits are same-day review rounds, not escaped defects. Expect
to keep a small share, and prefer incident records where you have them.
"""
import collections
import re
import sys

from . import core


def git(repo, *a):
    return core.sh(*core.GIT, "-C", repo, *a, env=core.GIT_ENV).stdout


def files_of(repo, c):
    return [f for f in git(repo, "show", "--no-show-signature", "--no-ext-diff", "--no-textconv", "--name-only", "--format=", c).split("\n") if f]


def add_args(ap):
    ap.add_argument("repo")
    ap.add_argument("--grep", default=r"^fix|bug|regress|broke|revert|hotfix", help="regex on the commit subject")
    ap.add_argument("--ext", default="py,js,ts,tsx,java,cs,go,rb,cbl,cob,cpy,jcl,sql")
    ap.add_argument("--test-re", default=r"(^|/)tests?/|_test\.|\.test\.|(^|/)test_|Tests?\.(java|cs)$")
    ap.add_argument("--top", type=int, default=25)


def candidates(repo, grep, ext, test_re):
    exts = tuple("." + e for e in ext.split(","))
    is_code = lambda f: f.lower().endswith(exts) and not re.search(test_re, f)
    rows = []
    for line in git(repo, "log", "--no-show-signature", "--no-merges", "--format=%H\t%ct\t%s").split("\n"):
        if not line:
            continue
        h, ct, subj = line.split("\t", 2)
        if not re.search(grep, subj, re.I):
            continue
        fix_files = [f for f in files_of(repo, h) if is_code(f)]
        blame = collections.Counter()
        for f in fix_files:
            diff = git(repo, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "-U0", h + "^", h, "--", f)
            for m in re.finditer(r"^@@ -(\d+)(?:,(\d+))? \+", diff, re.M):
                start, n = int(m.group(1)), int(m.group(2) or 1)
                if n == 0:
                    continue  # pure addition: nothing to blame
                for bl in git(repo, "blame", "--no-textconv", "-l", "-s", "-L", f"{start},+{n}", h + "^", "--", f).split("\n"):
                    if bl:
                        blame[bl.split()[0].lstrip("^")] += 1
        if not blame:
            continue
        intro, hits = blame.most_common(1)[0]
        intro = git(repo, "rev-parse", intro).strip()
        if not intro:
            continue
        intro_files = set(files_of(repo, intro))
        intro_time = int(git(repo, "show", "-s", "--no-show-signature", "--format=%ct", intro).strip() or 0)
        rows.append(dict(
            fix=h, intro=intro, days=(int(ct) - intro_time) / 86400,
            between=int(git(repo, "rev-list", "--count", f"{intro}..{h}^").strip() or 0),
            cross=[f for f in fix_files if f not in intro_files], n_fix_files=len(fix_files),
            share=hits / sum(blame.values()), subject=subj,
            intro_subject=git(repo, "show", "-s", "--no-show-signature", "--format=%s", intro).strip()))
    rows.sort(key=lambda r: (bool(r["cross"]), r["between"] > 0, r["share"], r["days"]), reverse=True)
    return rows


def main(a):
    rows = candidates(a.repo, a.grep, a.ext, a.test_re)
    for r in rows[: a.top]:
        print(f"fix {r['fix'][:9]}  intro {r['intro'][:9]}  gap {r['days']:.1f}d/{r['between']} commits  "
              f"blame-share {r['share']:.0%}  fix-files {r['n_fix_files']}  cross-files {len(r['cross'])}")
        print(f"   fix:   {r['subject'][:110]}")
        print(f"   intro: {r['intro_subject'][:110]}")
        if r["cross"]:
            print(f"   cross: {', '.join(r['cross'][:6])}")
    print(f"\n{len(rows)} fix commits with blameable code changes", file=sys.stderr)
