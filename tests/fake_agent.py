#!/usr/bin/env python3
"""A stand-in agent for tests. Takes the Claude Code flags, prints fixed stream-json.

It "catches" the demo defect only when a tool server is configured, so tests
can tell the arms apart. FAKE_MODE changes one thing at a time:
  outside   read a path outside the snapshot
  mcp_fail  report the tool server as failed
  no_tool   have a tool server but never call it
  leak      report operator skills as loaded
  dotted    name the symbol as `stock.returns.restock_return()`
  relative  read ../../outside through a relative path
  search    grep for text that looks like a path
  no_answer end without the JSON answer
  missing   start without the tool server it was given
  tool_path ask the tool server about a project folder outside the snapshot
  nullbyte  read a path with a null byte in it
  crash     end with an error that is not a cap
It also records what it saw in the working directory to FAKE_LOG.
"""
import json
import os
import sys

args = sys.argv[1:]
mode = os.environ.get("FAKE_MODE", "")
with open(args[args.index("--mcp-config") + 1]) as f:
    servers = json.load(f)["mcpServers"]
has_tool = bool(servers)
cwd = os.getcwd()

if os.environ.get("FAKE_LOG"):
    with open(os.environ["FAKE_LOG"], "a") as f:
        f.write(json.dumps({"has_tool": has_tool, "index_present": os.path.exists(".fake_index"),
                            "instructions": "--append-system-prompt" in args,
                            "restricted": "--restricted" in args, "cwd": cwd,
                            "servers": servers, "env_keys": sorted(os.environ)}) + "\n")

out = [{"type": "system", "subtype": "init", "tools": ["Read", "Grep", "Glob"],
        "mcp_servers": [{"name": n, "status": "failed" if mode == "mcp_fail" else "connected"}
                        for n in ([] if mode == "missing" else servers)],
        "plugins": [{"name": "built-in", "path": "builtin"}],
        "skills": ["leaked-skill"] if mode == "leak" else [], "slash_commands": []}]
target = {"outside": "/etc/hosts", "relative": "../../outside", "nullbyte": "a\x00b"}.get(mode, os.path.join(cwd, "CHANGE.diff"))
calls = [{"type": "tool_use", "name": "Read", "input": {"file_path": target}}]
if mode == "search":
    calls.append({"type": "tool_use", "name": "Grep", "input": {"pattern": "/api/v1/users", "path": "stock"}})
if has_tool and mode != "no_tool":
    calls.append({"type": "tool_use", "name": "mcp__graph__callers", "input": dict(
        {"symbol": "adjust", "query": "/api/v1/users"}, **({"projectPath": os.path.expanduser("~")} if mode == "tool_path" else {}))})
out.append({"type": "assistant", "message": {"content": calls}})

symbol = "stock.returns.restock_return()" if mode == "dotted" else "restock_return"
hit = {"file": "stock/returns.py", "symbol": symbol, "why": "adjusts without recording"}
miss = {"file": "stock/receiving.py", "symbol": "receive", "why": "adjusts the shelf"}
locations = [miss, hit] if has_tool else [miss]
text = "Findings." if mode == "no_answer" else "Findings.\n```json\n" + json.dumps({"locations": locations}) + "\n```"
out.append({"type": "result", "subtype": "error_during_execution" if mode == "crash" else "success",
            "is_error": mode == "crash", "result": text, "num_turns": 3,
            "total_cost_usd": 0.25 if has_tool else 0.2,
            "usage": {"input_tokens": 100, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
                      "output_tokens": 50}})
print("\n".join(json.dumps(e) for e in out))
