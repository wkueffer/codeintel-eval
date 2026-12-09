"""Build a tiny repository with a planted escaped defect, and a case file for it.

Used by the tests and by `python3 -m codeintel_eval demo DIR`, so the whole
pipeline can be tried without any private code. Dates and identity are fixed,
so the commit ids are the same on every machine.
"""
import json
import os
import subprocess

BASE = {
    "stock/shelf.py": 'ON_HAND = {}\n\n\ndef adjust(sku, qty):\n    ON_HAND[sku] = ON_HAND.get(sku, 0) + qty\n    return ON_HAND[sku]\n',
    "stock/ledger.py": ('MOVES = []\n\n\ndef record_move(sku, qty):\n    MOVES.append((sku, qty))\n\n\n'
                        'def was_recorded(sku, qty):\n    return (sku, qty) in MOVES\n'),
    "stock/receiving.py": ('from stock.ledger import record_move\nfrom stock.shelf import adjust\n\n\n'
                           'def receive(sku, qty):\n    total = adjust(sku, qty)\n    record_move(sku, qty)\n    return total\n'),
    "stock/returns.py": ('from stock.shelf import adjust\n\n\n'
                         'def restock_return(sku, qty):\n    return adjust(sku, qty)\n'),
    "stock/audit.py": 'FLAGGED = set()\n\n\ndef flag(sku):\n    FLAGGED.add(sku)\n\n\ndef on_shelf_change(sku, qty):\n    pass\n',
}
CHANGE = {
    "stock/audit.py": ('from stock.ledger import was_recorded\n\nFLAGGED = set()\n\n\ndef flag(sku):\n    FLAGGED.add(sku)\n\n\n'
                       'def on_shelf_change(sku, qty):\n    if not was_recorded(sku, qty):\n        flag(sku)\n'),
}
FIX = {
    "stock/returns.py": ('from stock.ledger import record_move\nfrom stock.shelf import adjust\n\n\n'
                         'def restock_return(sku, qty):\n    total = adjust(sku, qty)\n'
                         '    record_move(sku, qty)\n    return total\n'),
}
STEPS = [(BASE, "Stock room: shelf counts, receiving, returns, audit"),
         (CHANGE, "A shelf change with no ledger entry is flagged for audit"),
         (FIX, "fix: restocking a return records the move, so it is not flagged")]


def build(dest):
    """Create the repository under `dest/repo` and `dest/case.json`. Returns the case path."""
    repo = os.path.join(dest, "repo")
    os.makedirs(repo)
    env = {**os.environ, "GIT_AUTHOR_NAME": "demo", "GIT_AUTHOR_EMAIL": "demo@example.invalid",
           "GIT_COMMITTER_NAME": "demo", "GIT_COMMITTER_EMAIL": "demo@example.invalid"}
    git = lambda *a, **k: subprocess.run(["git", "-C", repo, "-c", "commit.gpgsign=false", *a],
                                         check=True, capture_output=True, text=True, env=k.get("env", env))
    git("init", "-q", "-b", "main")
    shas = []
    for n, (files, subject) in enumerate(STEPS):
        for rel, body in files.items():
            path = os.path.join(repo, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(body)
        date = f"2020-01-0{n + 1}T12:00:00+00:00"
        git("add", "-A")
        git("commit", "-q", "-m", subject, env={**env, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})
        shas.append(git("rev-parse", "HEAD").stdout.strip())
    case = {
        "id": "demo-restock-return",
        "repos": [{"path": "repo", "commit": shas[1], "dir": "."}],
        "change": {"dir": ".", "commit": shas[1]},
        "fix_commit": shas[2],
        "answer_key": [{"file": "stock/returns.py", "symbol": "restock_return"}],
        "notes": "The change assumes every shelf change is recorded. restock_return adjusts without recording.",
    }
    path = os.path.join(dest, "case.json")
    with open(path, "w") as f:
        json.dump(case, f, indent=2)
    return path
