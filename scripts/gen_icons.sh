#!/usr/bin/env bash
# Generate 512x512 PNG icons for the client and the probe.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FONT="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

need() { command -v "$1" >/dev/null 2>&1 || { echo "missing: $1" >&2; exit 1; }; }
need ffmpeg

make_icon() {
  local out="$1" color="$2" text="$3" size="$4"
  if [ -f "$FONT" ]; then
    ffmpeg -hide_banner -loglevel error -y \
      -f lavfi -i "color=c=0x0f1115:s=512x512" \
      -vf "drawtext=fontfile=$FONT:text='$text':fontcolor=$color:fontsize=$size:x=(w-text_w)/2:y=(h-text_h)/2" \
      -frames:v 1 "$out"
  else
    ffmpeg -hide_banner -loglevel error -y \
      -f lavfi -i "color=c=0x0f1115:s=512x512" \
      -vf "drawbox=x=96:y=196:w=320:h=120:color=$color:t=fill" \
      -frames:v 1 "$out"
  fi
  echo "$out"
}

make_icon "$ROOT/client/icon.png" "0xff0033" "KOKA" 96
make_icon "$ROOT/probe/icon.png" "0xd8b45a" "PROBE" 72
