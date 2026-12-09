"""Build history-free snapshots, run each arm, and record what happened."""
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time

from . import agents, scoring

PROMPT = """This workspace includes a change that just landed. Its commit subject was:

{subject}

The diff of that change is in CHANGE.diff at the top of the workspace. Read it first.

Task: find existing code outside the lines of that diff that the change most likely breaks, or that the change should have updated and did not. Do not list test files. Return at most {n} locations, most likely first.

End your answer with only a JSON object in this shape:
{{"locations": [{{"file": "path/from/workspace/top", "symbol": "function or class name", "why": "one sentence"}}]}}"""

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*$")


# git runs without the operator's own configuration, so no alias, filter,
# pager or external diff of theirs can change what an arm sees
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
           "GIT_NO_LAZY_FETCH": "1"}
GIT = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull]


def sh(*a, cwd=None, env=None, stdin=None):
    return subprocess.run(a, cwd=cwd, env=env, input=stdin, capture_output=True, text=True, errors="replace")


def git(repo, *a):
    """Run git and stop on failure. A silent failure here would give every arm an empty prompt."""
    p = sh(*GIT, "-C", repo, *a, env=GIT_ENV)
    if p.returncode:
        raise SystemExit(f"git {a[0]} failed in {repo}: {p.stderr.strip()[-300:]}")
    return p.stdout


def resolve(repo, rev):
    """A full commit id for `rev`. Text that is not a revision (such as an option) is refused."""
    return git(repo, "rev-parse", "--verify", "--end-of-options", f"{rev}^{{commit}}").strip()


def inside(root, p):
    """True when `p` (relative paths are taken from `root`) resolves to a place under `root`."""
    try:
        p = os.path.expanduser(p)
        full = os.path.realpath(p if os.path.isabs(p) else os.path.join(root, p))
        return os.path.commonpath([root, full]) == root
    except ValueError:  # a null byte, for one
        return False


def subst(v, m):
    if isinstance(v, str):
        for k, x in m.items():
            v = v.replace("{" + k + "}", x)
        return v
    if isinstance(v, list):
        return [subst(x, m) for x in v]
    if isinstance(v, dict):
        return {k: subst(x, m) for k, x in v.items()}
    return v


def _plain_rel(p):
    return p == "." or (not os.path.isabs(p) and all(NAME.match(s) for s in p.split("/")))


def load_case(path):
    """Read and check a case file. A case file is data: it must not be able to reach outside the workspace."""
    with open(path) as f:
        case = json.load(f)
    bad = lambda why: SystemExit(f"{path}: {why}")
    if not NAME.match(str(case.get("id", ""))):
        raise bad("id must be letters, digits, dot, dash or underscore")
    if not case.get("repos"):
        raise bad("repos is empty")
    base = os.path.dirname(os.path.abspath(path))
    for r in case["repos"]:
        r.setdefault("dir", ".")
        if not _plain_rel(r["dir"]):
            raise bad(f"repo dir {r['dir']!r} must be a plain relative path")
        p = os.path.expanduser(r["path"])
        r["path"] = p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
        r["commit"] = resolve(r["path"], r["commit"])
    dirs = [r["dir"] for r in case["repos"]]
    if len(set(dirs)) != len(dirs):
        raise bad("two repos share one dir")
    ch = case["change"]
    ch.setdefault("dir", ".")
    if ch["dir"] not in dirs:
        raise bad(f"change dir {ch['dir']!r} is not one of the repos")
    ch["commit"] = resolve(case["repos"][dirs.index(ch["dir"])]["path"], ch["commit"])
    keys = case.get("answer_key")
    if not isinstance(keys, list) or not keys:
        raise bad("answer_key is empty")
    for k in keys:
        if not k.get("file") or ".." in str(k["file"]).split("/") or not (k.get("symbol") or k.get("symbol_re")):
            raise bad(f"answer_key entry needs a file and a symbol: {k}")
        try:
            re.compile(k.get("symbol_re", ""))
        except re.error as e:
            raise bad(f"answer_key symbol_re is not a valid pattern: {e}")
    return case


def _drop_escaping_links(dest):
    """Remove symlinks that point outside `dest`, so no tool can follow one to the original repository."""
    dropped = []
    for folder, dirs, files in os.walk(dest):
        for n in dirs + files:
            p = os.path.join(folder, n)
            if os.path.islink(p) and not inside(dest, p):
                os.unlink(p)
                dropped.append(os.path.relpath(p, dest))
    return dropped


def _export(repo, sha, sub, dest):
    """Write the files of commit `sha` under `sub`, byte for byte.

    Reads objects directly, so attributes, filters and export rules in the
    repository have no say in what is written. Nothing is ever written over
    or through an entry that already exists.
    """
    listing = subprocess.run([*GIT, "-C", repo, "ls-tree", "-r", "-z", sha], capture_output=True, check=True,
                             env=GIT_ENV).stdout
    todo = []
    for entry in filter(None, listing.split(b"\0")):
        meta, name = entry.split(b"\t", 1)
        mode, kind, blob = meta.split()
        parts = name.split(b"/")
        if kind != b"blob":
            continue  # a submodule: its code is not in this repository
        if any(p in (b"", b".", b"..") or p.lower() == b".git" for p in parts):
            raise SystemExit(f"{repo}: refusing the file name {name!r}")
        todo.append((mode, blob, os.path.join(os.fsencode(sub), name)))
    with tempfile.TemporaryFile() as ids:
        ids.write(b"".join(blob + b"\n" for _, blob, _ in todo))
        ids.seek(0)
        with subprocess.Popen([*GIT, "-C", repo, "cat-file", "--batch"], stdin=ids, stdout=subprocess.PIPE,
                              env=GIT_ENV) as p:
            for mode, blob, path in todo:
                head = p.stdout.readline().split()
                if len(head) != 3 or head[1] != b"blob":
                    p.kill()
                    raise SystemExit(f"{repo}: the object for {os.fsdecode(path)} is missing or not a file")
                body = p.stdout.read(int(head[2]))
                p.stdout.read(1)
                if not inside(dest, os.fsdecode(os.path.dirname(path))):
                    p.kill()
                    raise SystemExit(f"{repo}: {os.fsdecode(path)} would land outside the workspace")
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if os.path.lexists(path):
                    # two names that are one file here (differing only by case, say): the
                    # earlier one may be a link, and writing would follow it
                    p.kill()
                    raise SystemExit(f"{repo}: {os.fsdecode(path)} collides with another file name on this file system")
                if mode == b"120000":
                    os.symlink(body, path)
                    continue
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o755 if mode == b"100755" else 0o644)
                with os.fdopen(fd, "wb") as f:
                    f.write(body)
        if p.returncode:
            raise SystemExit(f"{repo}: could not read the files of {sha[:9]}")


def build_snapshot(case, dest):
    """Export every repo at its defect commit into `dest`, with no history.

    Returns (subject line of the causing change, symlinks removed). The fix
    is not reachable from the result: it is a new repository with one commit.
    """
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    dest = os.path.realpath(dest)
    dropped = []
    for r in case["repos"]:
        sub = os.path.join(dest, r["dir"])
        if not inside(dest, sub):
            raise SystemExit(f"repo dir {r['dir']!r} leaves the workspace")
        os.makedirs(sub, exist_ok=True)
        _export(r["path"], resolve(r["path"], r["commit"]), sub, dest)
        dropped += _drop_escaping_links(dest)
    ch = case["change"]
    src = next(r["path"] for r in case["repos"] if r["dir"] == ch["dir"])
    sha = resolve(src, ch["commit"])
    subject = git(src, "show", "-s", "--no-show-signature", "--format=%s", sha).strip()
    diff = git(src, "diff", "--no-ext-diff", "--no-textconv", "--no-color", sha + "^", sha)
    if not subject or not diff.strip():
        raise SystemExit(f"the causing change {sha[:9]} has an empty subject or an empty diff")
    diff_path = os.path.join(dest, "CHANGE.diff")
    if os.path.isdir(diff_path) and not os.path.islink(diff_path):
        raise SystemExit("the repository has a folder named CHANGE.diff at its top; the runner needs that name")
    if os.path.lexists(diff_path):
        os.unlink(diff_path)  # never write through a link the repository supplied
    with open(diff_path, "w") as f:
        f.write(diff)
    quiet = ["-c", "user.name=eval", "-c", "user.email=eval@example.invalid", "-c", "commit.gpgsign=false"]
    for cmd in (["init", "-q"], ["add", "-A"], [*quiet, "commit", "-q", "--no-verify", "-m", "snapshot"]):
        git(dest, *cmd)
    return subject, dropped


def tool_env(home, extra):
    """The whole environment a third-party tool gets: no credentials, and a throwaway home."""
    return {"PATH": os.environ.get("PATH", ""), "LANG": os.environ.get("LANG", "C.UTF-8"),
            "HOME": home, "TMPDIR": home, **extra}


def wrap_servers(servers, home):
    """Start each local tool server through `env -i`, so it does not inherit the agent's environment."""
    out = {}
    for name, s in servers.items():
        if "command" in s:
            pairs = [f"{k}={v}" for k, v in tool_env(home, s.get("env", {})).items()]
            s = {**s, "command": "/usr/bin/env", "args": ["-i", *pairs, s["command"], *s.get("args", [])]}
            s.pop("env", None)
        out[name] = s
    return out


def one_run(case, arm, agent, root, scratch, out_dir, i, opts, subject):
    servers = wrap_servers(arm.get("mcp", {}), os.path.join(scratch, "home"))
    instructions = None
    if arm.get("instructions_file"):
        with open(arm["instructions_file"]) as f:
            instructions = f.read()
    cmd = agent.command(PROMPT.format(subject=subject, n=opts["top"]), servers,
                        instructions, opts["model"], opts["budget"], scratch)
    t0 = time.time()
    p = sh(*cmd, cwd=root, stdin="", env={**os.environ, **agent.env})
    wall = round(time.time() - t0, 1)
    with open(os.path.join(out_dir, f"run{i}.jsonl"), "w") as f:
        f.write(p.stdout)
    a = agent.parse(p.stdout)

    # A void run says nothing about the arm and is left out. An error is the
    # agent's own failure (no answer, out of budget) and counts as a miss.
    void = None
    if not a["started"]:
        void = f"agent did not start: {p.stderr.strip()[-200:]}"
    elif a["broken"]:
        void = f"agent run failed: {a['broken']}"
    elif a["leaked"]:
        void = "operator skills, commands or plugins were loaded"
    elif any(a["mcp_status"].get(n) != "connected" for n in servers):
        void = f"tool server not connected: {a['mcp_status']}"
    else:
        # Text a tool server was given counts as a path when it names something that exists.
        named = [x for x in a["maybe_paths"] if os.path.exists(os.path.expanduser(x))]
        outside = [x for x in a["paths"] + named if not inside(root, x)]
        if outside:
            void = f"touched a path outside the snapshot: {outside[0]}"
    locations = scoring.parse_answer(a["text"])
    error = a["error"] or (None if locations is not None else "no parseable answer")
    ranks = scoring.score(locations, case["answer_key"], opts["top"])
    return dict(run=i, wall_s=wall, cost=a["cost"], tokens=a["tokens"], turns=a["turns"],
                tools=a["tools"], tool_calls=a["tool_calls"], void=void, error=error,
                n_listed=len(locations or []), ranks=ranks,
                caught=all(x is not None for x in ranks),
                near_miss=scoring.near_miss(a["text"], case["answer_key"], ranks))


def run_arm(case, name, arm, agent, work, opts, here):
    out_dir = os.path.join(work, name)
    os.makedirs(out_dir)
    config = hashlib.sha256(json.dumps(arm, sort_keys=True).encode()).hexdigest()[:12]
    # The agent works in a temporary folder away from the results, so earlier
    # results (which hold answer keys) are not next to it.
    scratch = os.path.realpath(tempfile.mkdtemp(prefix="codeintel-eval-"))
    root = os.path.join(scratch, "snapshot")
    home = os.path.join(scratch, "home")
    os.makedirs(home)
    try:
        subject, dropped = build_snapshot(case, root)
        arm = subst(arm, {"root": root, "here": here})
        index_s = None
        if arm.get("index"):
            t0 = time.time()
            p = sh(*arm["index"], cwd=root, env=tool_env(home, arm.get("index_env", {})))
            index_s = round(time.time() - t0, 1)
            if p.returncode:
                raise SystemExit(f"index command failed for arm {name}: {(p.stderr or p.stdout)[-400:]}")
        runs = [one_run(case, arm, agent, root, scratch, out_dir, i, opts, subject)
                for i in range(1, opts["runs"] + 1)]
    finally:
        if not opts.get("keep_snapshots"):
            shutil.rmtree(scratch, ignore_errors=True)
    return name, dict(index_s=index_s, has_tool=bool(arm.get("mcp")), control=arm.get("control"), config=config,
                      dropped_symlinks=dropped, snapshot=root if opts.get("keep_snapshots") else None, runs=runs)


def run_case(case_path, arms_path, opts):
    """Run every arm on one case. Returns (results dict, path of results.json)."""
    case = load_case(case_path)
    with open(arms_path) as f:
        arms = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    if opts.get("only"):
        arms = {k: arms[k] for k in opts["only"]}
    for name in arms:
        if not NAME.match(name):
            raise SystemExit(f"arm name {name!r} must be letters, digits, dot, dash or underscore")
    here = os.path.dirname(os.path.abspath(arms_path))
    agent = agents.get(opts["agent"], opts.get("agent_bin"))
    model = opts.get("model") or agent.default_model
    opts = {**opts, "model": model}
    work = os.path.join(os.path.abspath(opts["out"]), case["id"], opts.get("stamp") or time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(work)
    with concurrent.futures.ThreadPoolExecutor(max(1, len(arms))) as ex:
        done = dict(ex.map(lambda kv: run_arm(case, kv[0], kv[1], agent, work, opts, here), arms.items()))
    results = dict(case_id=case["id"], answer_key=case["answer_key"], agent=agent.name,
                   agent_version=agent.version(), model=model, top=opts["top"], budget=opts["budget"], arms=done)
    path = os.path.join(work, "results.json")
    with open(path, "w") as f:
        json.dump(results, f, indent=1)
    return results, path
