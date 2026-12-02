#!/usr/bin/env bash
# Local development hub: stub source + generated fixtures.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FIXTURES="$ROOT/server/fixtures"

if [ ! -f "$FIXTURES/sample_720.mp4" ]; then
  echo "fixtures missing, generating..."
  "$ROOT/scripts/gen_fixtures.sh"
fi

export KOKA_SOURCE="${KOKA_SOURCE:-stub}"
export KOKA_STUB_FIXTURE="${KOKA_STUB_FIXTURE:-$FIXTURES/sample_720.mp4}"
export KOKA_FIXTURES_DIR="${KOKA_FIXTURES_DIR:-$FIXTURES}"
export KOKA_DATA_DIR="${KOKA_DATA_DIR:-$ROOT/.dev/data}"
export KOKA_CACHE_DIR="${KOKA_CACHE_DIR:-$ROOT/.dev/cache}"
export KOKA_LOG_LEVEL="${KOKA_LOG_LEVEL:-INFO}"

echo "hub: http://0.0.0.0:${KOKA_PORT:-8080}  source=$KOKA_SOURCE"
exec python3 "$ROOT/server/koka_hub.py"
