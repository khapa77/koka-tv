#!/usr/bin/env bash
# Install and launch the probe on the TV.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TV_IP="${TV_IP:-192.168.1.189}"
TV_TARGET="${TV_TARGET:-UE49M5510}"
WGT="${1:-$ROOT/dist/KokaProbe.wgt}"
TIZEN="${TIZEN:-tizen}"

[ -f "$WGT" ] || { echo "missing $WGT (run scripts/build_probe.sh)" >&2; exit 1; }

sdb connect "$TV_IP:26101"
"$TIZEN" install -n "$(basename "$WGT")" -t "$TV_TARGET" -- "$(dirname "$WGT")"
"$TIZEN" run -p KokaProbe.Probe -t "$TV_TARGET"

echo
echo "logs: sdb dlog | grep -E 'PROBE|Koka'"
