"""Agent adapters: how to start a headless coding agent and read what it did.

Everything that is specific to one agent CLI lives here: its flags, its tool
server configuration format, its output format, and what a clean start looks
like. The rest of the package only sees the dictionary `parse` returns.

One adapter ships: Claude Code. See docs/HARNESSES.md for what another agent
must be able to do before an adapter for it can be trusted.
"""
import json
import os
import re
import subprocess


def _paths(tool, inp):
    """File system locations a tool call names. Search text is not a path."""
    out = [inp[k] for k in ("file_path", "path") if isinstance(inp.get(k), str)]
    for k in (("pattern",) if tool == "Glob" else ()) + ("glob",):
        v = inp.get(k)
        if not isinstance(v, str):
            continue
        parts = v.split("/")
        if ".." in parts:  # keep everything up to the last climb, wildcards or not
            last = len(parts) - 1 - parts[::-1].index("..")
            out.append("/".join("x" if re.search(r"[*?\[{]", p) else p for p in parts[:last + 1]))
        elif v.startswith(("/", "~")):
            out.append(re.split(r"[*?\[{]", v)[0])
    return out


def _server_paths(v, key=""):
    """From a tool server call: (values of path-like keys, other text that could be a path)."""
    sure, maybe = [], []
    if isinstance(v, dict):
        for k, x in v.items():
            s, m = _server_paths(x, str(k).lower())
            sure, maybe = sure + s, maybe + m
    elif isinstance(v, list):
        for x in v:
            s, m = _server_paths(x, key)
            sure, maybe = sure + s, maybe + m
    elif isinstance(v, str) and v:
        if any(w in key for w in ("path", "dir", "root", "cwd", "folder")):
            sure.append(v)
        elif v.startswith(("/", "~")):
            maybe.append(v)
    return sure, maybe


class ClaudeCode:
    """Claude Code CLI in print mode, restricted to read-only file tools."""

    name = "claude-code"
    default_model = "claude-sonnet-5-5"
    builtin_tools = {"Read", "Grep", "Glob"}
    caps = {"error_max_turns", "error_max_budget_usd"}
    # added to the agent's environment: no usage reporting, update checks or other side traffic
    env = {"CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "DISABLE_TELEMETRY": "1"}

    def __init__(self, binary="claude"):
        self.binary = binary

    def version(self):
        try:
            p = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return p.stdout.strip().split("\n")[0] or None

    def command(self, prompt, servers, instructions, model, budget, scratch):
        """The command line for one run. `scratch` is a folder outside the workspace for config files."""
        mcp_path = os.path.join(scratch, "mcp.json")
        with open(mcp_path, "w") as f:
            json.dump({"mcpServers": servers}, f)
        cmd = [self.binary, "-p", prompt,
               # no shell, file tools confined to the working directory, and the
               # operator's own settings, hooks and plugins are not loaded
               "--restricted", "--strict-mcp-config", "--mcp-config", mcp_path,
               "--disable-slash-commands", "--tools", ",".join(sorted(self.builtin_tools)),
               "--model", model, "--no-session-persistence",
               "--max-budget-usd", str(budget), "--output-format", "stream-json", "--verbose"]
        if servers:
            cmd += ["--allowedTools", ",".join("mcp__" + s for s in servers)]
        if instructions:
            cmd += ["--append-system-prompt", instructions]
        return cmd

    def parse(self, stdout):
        r = dict(tools={}, tool_calls=0, mcp_status={}, leaked=False, paths=[], maybe_paths=[], builtin_tools=[],
                 cost=None, tokens=None, turns=None, text="", error=None, broken=None, started=False,
                 telemetry_off=None)
        for line in stdout.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            kind = e.get("type")
            if kind == "system" and e.get("subtype") == "init":
                r["started"] = True
                r["telemetry_off"] = e.get("analytics_disabled")
                r["mcp_status"] = {s.get("name"): s.get("status") for s in e.get("mcp_servers", [])}
                own_plugins = [p for p in e.get("plugins", []) if p.get("path") != "builtin"]
                r["leaked"] = bool(e.get("skills") or e.get("slash_commands") or own_plugins)
                r["builtin_tools"] = [t for t in e.get("tools", []) if not t.startswith("mcp__")]
            elif kind == "assistant":
                for b in e.get("message", {}).get("content", []):
                    if b.get("type") != "tool_use":
                        continue
                    r["tools"][b["name"]] = r["tools"].get(b["name"], 0) + 1
                    if b["name"].startswith("mcp__"):
                        r["tool_calls"] += 1
                        sure, maybe = _server_paths(b.get("input") or {})
                        r["paths"] += sure
                        r["maybe_paths"] += maybe
                    else:
                        r["paths"] += _paths(b["name"], b.get("input") or {})
            elif kind == "result":
                u = e.get("usage") or {}
                r["cost"] = e.get("total_cost_usd")
                r["turns"] = e.get("num_turns")
                r["tokens"] = sum(u.get(k, 0) or 0 for k in (
                    "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
                r["text"] = e.get("result") or ""
                if e.get("is_error"):
                    # Hitting a cap is the agent's own failure. Anything else
                    # (network, sign-in, a crash) says nothing about the arm.
                    kind = e.get("subtype") or "agent error"
                    r["error" if kind in self.caps else "broken"] = kind
        return r

    def preflight_problems(self, r):
        """What is wrong with a run that was started with no tool server and no instructions."""
        out = []
        if r["leaked"]:
            out.append("operator skills, commands or plugins were loaded into the run")
        if r["mcp_status"]:
            out.append(f"unexpected tool servers: {sorted(r['mcp_status'])}")
        extra = sorted(set(r["builtin_tools"]) - self.builtin_tools)
        if extra:
            out.append(f"unexpected built-in tools: {extra}")
        return out


ADAPTERS = {ClaudeCode.name: ClaudeCode}


def get(name, binary=None):
    if name not in ADAPTERS:
        raise SystemExit(f"unknown agent {name!r}; known: {', '.join(ADAPTERS)}")
    return ADAPTERS[name](binary) if binary else ADAPTERS[name]()
