#!/bin/sh
# Install one pinned CodeGraph release under vendor/ only, and capture the
# instructions its installer would add to an agent. Nothing is installed
# globally and your own agent configuration is not touched: the installer
# runs with an empty environment against a throwaway home directory that is
# deleted afterwards. To move to a newer release, change VERSION here and the
# "version" field of each arm in arms/codegraph.json, then rerun every arm.
# Results from arms with different version fields are never merged.
set -eu
VERSION=1.6.4
here=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$here/vendor"

npm install --prefix "$here/vendor" --save-exact "@colbymchenry/codegraph@$VERSION" --ignore-scripts --no-audit --no-fund

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/home" "$tmp/project"
bin="$here/vendor/node_modules/.bin/codegraph"
quiet="env -i PATH=$PATH HOME=$tmp/home TMPDIR=$tmp CODEGRAPH_TELEMETRY=0 DO_NOT_TRACK=1 CODEGRAPH_NO_DOWNLOAD=1"
(cd "$tmp/project" && $quiet "$bin" install --target=claude --location=local --yes >/dev/null)
cp "$tmp/project/.claude/CLAUDE.md" "$here/vendor/codegraph-instructions.md"

echo "CodeGraph $($quiet "$bin" --version) installed in vendor/"
echo "Vendor instructions saved to vendor/codegraph-instructions.md. Read that file: it becomes part of an agent's instructions."
