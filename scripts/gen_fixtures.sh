#!/usr/bin/env bash
# Generate local test media: H.264/AAC MP4, VP9/Opus WebM, HLS VOD (fMP4).
# Usage: scripts/gen_fixtures.sh [output-dir]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/server/fixtures}"
mkdir -p "$OUT"

need() { command -v "$1" >/dev/null 2>&1 || { echo "missing: $1" >&2; exit 1; }; }
need ffmpeg

echo "[1/6] 1080p H.264 + AAC (12 s)"
ffmpeg -hide_banner -loglevel error -y \
  -f lavfi -i "testsrc2=size=1920x1080:rate=30" \
  -f lavfi -i "sine=frequency=440:sample_rate=48000" \
  -t 12 -c:v libx264 -preset veryfast -profile:v high -level 4.1 -pix_fmt yuv420p \
  -c:a aac -b:a 128k -ac 2 -movflags +faststart "$OUT/sample_1080.mp4"

echo "[2/6] 720p H.264 + AAC (10 s)"
ffmpeg -hide_banner -loglevel error -y \
  -f lavfi -i "testsrc2=size=1280x720:rate=30" \
  -f lavfi -i "sine=frequency=660:sample_rate=48000" \
  -t 10 -c:v libx264 -preset veryfast -profile:v high -level 4.0 -pix_fmt yuv420p \
  -c:a aac -b:a 128k -ac 2 -movflags +faststart "$OUT/sample_720.mp4"

echo "[3/6] VP9 video only (8 s) — isolates the VP9 codec from Opus"
ffmpeg -hide_banner -loglevel error -y -i "$OUT/sample_720.mp4" -t 8 -an \
  -c:v libvpx-vp9 -deadline realtime -cpu-used 8 -b:v 800k \
  "$OUT/sample_vp9_video.webm"

echo "[4/6] VP9 + Opus (8 s) — must be rejected/transcoded on a 2017 FHD TV"
ffmpeg -hide_banner -loglevel error -y -i "$OUT/sample_720.mp4" -t 8 \
  -c:v libvpx-vp9 -deadline realtime -cpu-used 8 -b:v 800k \
  -c:a libopus -b:a 96k "$OUT/sample_vp9.webm"

echo "[5/6] MP4 with two AAC audio tracks (10 s)"
ffmpeg -hide_banner -loglevel error -y \
  -i "$OUT/sample_720.mp4" -f lavfi -i "sine=frequency=880:sample_rate=48000" \
  -t 10 -map 0:v:0 -map 0:a:0 -map 1:a:0 -c:v copy -c:a aac -b:a 96k -ac 2 \
  -metadata:s:a:0 language=eng -metadata:s:a:1 language=rus \
  -movflags +faststart "$OUT/sample_two_audio.mp4"

echo "[6/6] HLS VOD fMP4 (from 720p)"
rm -rf "$OUT/sample_hls" && mkdir -p "$OUT/sample_hls"
ffmpeg -hide_banner -loglevel error -y -i "$OUT/sample_720.mp4" -c copy \
  -f hls -hls_time 2 -hls_playlist_type vod \
  -hls_segment_type fmp4 -hls_fmp4_init_filename init.mp4 \
  -hls_segment_filename "$OUT/sample_hls/%03d.m4s" "$OUT/sample_hls/index.m3u8"
# Tizen 3.0 does not support EXT-X-PLAYLIST-TYPE; drop it.
grep -v '^#EXT-X-PLAYLIST-TYPE' "$OUT/sample_hls/index.m3u8" > "$OUT/sample_hls/index.m3u8.tmp"
mv "$OUT/sample_hls/index.m3u8.tmp" "$OUT/sample_hls/index.m3u8"

echo "done: $OUT"
ls -lh "$OUT" | sed -n '1,12p'
