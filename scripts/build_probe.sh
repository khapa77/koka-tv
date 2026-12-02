#!/usr/bin/env bash
# Build the signed probe WGT (M0).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TIZEN="${TIZEN:-tizen}"
PROFILE="${TIZEN_PROFILE:-koka}"
OUT="$ROOT/dist"

command -v "$TIZEN" >/dev/null 2>&1 || {
  echo "tizen CLI not found. See docs/INSTALL_TV.md" >&2
  exit 1
}

mkdir -p "$OUT"
rm -f "$ROOT"/probe/*.wgt

"$TIZEN" package -t wgt -s "$PROFILE" -- "$ROOT/probe"

WGT="$(find "$ROOT/probe" "$OUT" -maxdepth 2 -name '*.wgt' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n1 | cut -d' ' -f2-)"
if [ -z "$WGT" ]; then
  echo "packaging produced no .wgt" >&2
  exit 1
fi

cp "$WGT" "$OUT/KokaProbe.wgt"
echo "built: $OUT/KokaProbe.wgt"
