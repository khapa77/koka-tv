#!/usr/bin/env bash
# Build a signed client WGT. Requires Tizen Studio CLI and a Samsung TV
# certificate profile whose distributor certificate contains the TV DUID.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TIZEN="${TIZEN:-tizen}"
PROFILE="${TIZEN_PROFILE:-koka}"
OUT="$ROOT/dist"

command -v "$TIZEN" >/dev/null 2>&1 || {
  echo "tizen CLI not found. Install Tizen Studio (Web CLI + TV extension)." >&2
  echo "See docs/INSTALL_TV.md" >&2
  exit 1
}

mkdir -p "$OUT"
rm -f "$ROOT"/client/*.wgt

echo "profile: $PROFILE"
"$TIZEN" package -t wgt -s "$PROFILE" -- "$ROOT/client"

WGT="$(find "$ROOT/client" "$OUT" -maxdepth 2 -name '*.wgt' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n1 | cut -d' ' -f2-)"
if [ -z "$WGT" ]; then
  echo "packaging produced no .wgt (check the certificate profile)" >&2
  exit 1
fi

cp "$WGT" "$OUT/Koka.wgt"
echo "built: $OUT/Koka.wgt"
