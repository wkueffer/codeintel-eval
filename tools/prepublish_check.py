#!/usr/bin/env python3
"""Fail if anything git would publish contains a private string.

Put one regex per line in `.private-patterns` at the repository top (that
file is ignored by git). Run this before every commit and again before every
push. Safe to run any number of times; it changes nothing.

It checks file bodies, file names, staged content, the text of every commit
already in history (changes and messages), tag messages, and the name and
email a new commit would carry.

It cannot see a private fact that has been reworded, split across lines,
encoded or compressed, and it does not look at commit dates, branch names
or anything outside the repository (such as the hosting account's name).
Read what you publish.

Pass --identity-ok when you have decided to publish under the name and email
git is configured with.
"""
import os
import re
import subprocess
import sys

top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
plist = os.path.join(top, ".private-patterns")
if not os.path.exists(plist):
    sys.exit("no .private-patterns file: nothing to check against")
with open(plist) as f:
    patterns = [re.compile(x.strip(), re.I) for x in f if x.strip() and not x.startswith("#")]
if not patterns:
    sys.exit(".private-patterns holds no patterns: nothing to check against")


def git(*a):
    return subprocess.run(["git", "-C", top, *a], capture_output=True, text=True, errors="replace").stdout


if not git("rev-parse", "--show-toplevel").strip():
    sys.exit("not a git repository: nothing was checked")

hits = []


def scan(where, text):
    for n, line in enumerate(text.split("\n"), 1):
        for p in patterns:
            if p.search(line):
                hits.append(f"{where}:{n}: matches /{p.pattern}/")


files = [f for f in git("ls-files", "-co", "--exclude-standard", "-z").split("\0") if f]
for rel in files:
    scan(f"file name {rel}", rel)
    try:
        with open(os.path.join(top, rel), "rb") as f:
            raw = f.read()
    except OSError as e:
        hits.append(f"{rel}: could not be read ({e.strerror})")
        continue
    # a UTF-16 file has a zero byte in every other position
    scan(rel, raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", errors="replace"))
for rel in [f for f in git("diff", "--cached", "--name-only", "-z").split("\0") if f]:
    scan(f"staged {rel}", git("show", ":" + rel))
identity_ok = "--identity-ok" in sys.argv
if git("rev-parse", "--verify", "-q", "HEAD").strip():
    who = "" if identity_ok else "%an <%ae>%n%cn <%ce>%n"
    scan("history", git("log", "--all", "-p", "--text", f"--format=commit %H%n{who}%B"))
    scan("tag message", git("for-each-ref", "--format=%(refname) %(contents)", "refs/tags"))
if not identity_ok:
    scan("commit identity", f"{git('config', 'user.name').strip()} <{git('config', 'user.email').strip()}>")

for h in hits:
    print(h)
print(f"{len(hits)} private string(s) found; checked {len(files)} publishable files, staged content, history and identity")
sys.exit(1 if hits else 0)
