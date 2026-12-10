#!/usr/bin/env bash
# PreToolUse hook for the verifier subagent (declared in .claude/agents/verifier.md).
# Blocks shell commands that write files, except redirecting output into .harness/runs/.
# Heuristic, not a sandbox: see README "Known limits".
# Exit 2 = block (stderr is shown to Claude). Exit 0 = no decision.

INPUT=$(cat)
if command -v jq >/dev/null 2>&1; then
  CMD=$(printf '%s' "$INPUT" | jq -r '.tool_input.command // ""')
else
  CMD="$INPUT"   # jq missing: scan the whole JSON input (stricter, may over-block)
fi

deny() {
  echo "verifier-readonly: blocked ($1). The verifier may run checks but not modify files. Redirect logs only to .harness/runs/<run>/." >&2
  exit 2
}

# In-place edits, deletes, moves, patches, installs
if printf '%s' "$CMD" | grep -Eq '(^|[;&|[:space:]])(sed|perl)[[:space:]]+-[a-zA-Z]*i'; then deny "in-place edit"; fi
if printf '%s' "$CMD" | grep -Eq '(^|[;&|[:space:]])(rm|mv|cp|install|patch|truncate|dd|tee|chmod|chown|ln)[[:space:]]'; then deny "file-changing command"; fi
if printf '%s' "$CMD" | grep -Eq 'git[[:space:]]+(commit|push|reset|checkout|restore|stash|rebase|merge|clean|rm|mv|apply|am|cherry-pick|revert|tag)([[:space:]]|$)'; then deny "git write"; fi

# Redirections: allow only into .harness/runs/ ; allow 2>&1 and redirects to /dev/null
REDIRS=$(printf '%s' "$CMD" | grep -Eo '[0-9]?>>?[[:space:]]*[^[:space:];&|)]+' || true)
if [ -n "$REDIRS" ]; then
  while IFS= read -r r; do
    target=$(printf '%s' "$r" | sed -E 's/^[0-9]?>>?[[:space:]]*//')
    case "$target" in
      /dev/null|"&1"|"&2") ;;
      .harness/runs/*|./.harness/runs/*) ;;
      *) deny "redirect to $target" ;;
    esac
  done <<< "$REDIRS"
fi

exit 0
