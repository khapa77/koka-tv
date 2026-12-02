#!/usr/bin/env bash
# Create a single-file git bundle for offline transfer to another machine.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/../koka-tv.bundle}"

cd "$ROOT"
git bundle create "$OUT" --all
echo "created: $OUT"
echo
echo "on another machine:"
echo "  git clone $(basename "$OUT") koka-tv"
echo "  cd koka-tv && git remote set-url origin git@github.com:<user>/koka-tv.git"
