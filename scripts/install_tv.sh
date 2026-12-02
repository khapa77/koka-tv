#!/usr/bin/env bash
# Install and launch Koka on the TV. TV must be in Developer Mode and must
# list this machine's IP as the host PC.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TV_IP="${TV_IP:-192.168.1.189}"
TV_TARGET="${TV_TARGET:-UE49M5510}"
WGT="${1:-$ROOT/dist/Koka.wgt}"
TIZEN="${TIZEN:-tizen}"

[ -f "$WGT" ] || { echo "missing $WGT (run scripts/build_client.sh)" >&2; exit 1; }

command -v sdb >/dev/null 2>&1 || { echo "sdb not found (Tizen Studio)" >&2; exit 1; }

sdb connect "$TV_IP:26101"
sdb devices

echo "DUID:"
sdb -s "$TV_IP:26101" shell 0 getduid || true

"$TIZEN" install -n "$(basename "$WGT")" -t "$TV_TARGET" -- "$(dirname "$WGT")"
"$TIZEN" run -p Koka.Tv -t "$TV_TARGET"
