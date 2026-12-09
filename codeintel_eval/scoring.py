"""Read the agent's ranked answer and score it against the answer key."""
import json
import re


def parse_answer(text):
    """The last JSON object in the answer that has a `locations` list, or None."""
    for m in reversed(list(re.finditer(r"\{", text or ""))):
        try:
            obj, _ = json.JSONDecoder().raw_decode(text[m.start():])
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("locations"), list):
            return obj["locations"]
    return None


def norm_symbol(s):
    """`pkg.mod.Class.method()` and `method` compare equal."""
    s = str(s).strip().strip("`").split("(")[0].strip()
    return re.split(r"[.:#/\s]+", s)[-1] if s else ""


def norm_file(f):
    f = str(f).strip().strip("`").replace("\\", "/")
    while f.startswith("./"):
        f = f[2:]
    return f


def matches(loc, key):
    if not isinstance(loc, dict):
        return False
    f, kf = norm_file(loc.get("file", "")), norm_file(key["file"])
    if ".." in f.split("/") or not (f == kf or f.endswith("/" + kf)):
        return False
    if "symbol_re" in key:
        return bool(re.search(key["symbol_re"], str(loc.get("symbol", ""))))
    return norm_symbol(loc.get("symbol", "")) == norm_symbol(key["symbol"])


def score(locations, answer_key, top):
    """For each key item, the 1-based rank of the first match within `top`, or None."""
    listed = (locations or [])[:top]
    return [next((i for i, loc in enumerate(listed, 1) if matches(loc, k)), None) for k in answer_key]


def near_miss(text, answer_key, ranks):
    """Key symbols the answer mentions but that did not score. A person should look."""
    out = []
    for k, rank in zip(answer_key, ranks):
        name = norm_symbol(k.get("symbol", ""))
        if rank is None and name and re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text or ""):
            out.append(name)
    return out
