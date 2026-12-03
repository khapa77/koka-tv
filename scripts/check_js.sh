#!/usr/bin/env bash
# Syntax-check all client/probe JavaScript.  This does not replace an ES5
# parser but catches broken concatenation and syntax before packaging.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if ! command -v node >/dev/null 2>&1; then
  echo "node not found, skipping JS syntax check" >&2
  exit 0
fi

status=0
while IFS= read -r file; do
  if ! node --check "$file"; then
    status=1
  fi
done < <(find "$ROOT/client/js" "$ROOT/probe/js" -name '*.js' -type f | sort)

if [ "$status" -ne 0 ]; then
  echo "JavaScript syntax check failed" >&2
  exit 1
fi
echo "JavaScript syntax OK"
