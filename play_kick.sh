#!/usr/bin/env bash
# Play a Kick channel with streamlink + mpv using the Pi's V4L2 hardware H.264
# decoder (smooth 1080p60 at ~18% CPU). Launched by the controller for Kick
# channels; it appears fullscreen on top of the Chromium kiosk.
set -u

CH="$1"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOCK="$DIR/mpv.sock"
LOG="$DIR/mpv.log"

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"

# Replace any current playback. (The controller already stopped it and launches
# one player at a time, so no settling sleep is needed.)
pkill -f "/usr/bin/mpv" 2>/dev/null
pkill -f "streamlink https://kick.com" 2>/dev/null
rm -f "$SOCK"

MPV_ARGS=(--fullscreen --hwdec=v4l2m2m --vo=dmabuf-wayland --no-osc --no-input-default-bindings --no-input-cursor --cursor-autohide=always --osd-font-size=38 --osd-align-x=left --osd-align-y=bottom --osd-margin-x=50 --osd-margin-y=45 --osd-border-style=opaque-box "--osd-back-color=#000000" --really-quiet --force-window=yes "--input-ipc-server=$SOCK")

# $2 = HLS URL the controller already resolved (warm streamlink session): play it
# directly. Without it, streamlink finds the stream itself (slower start).
if [ -n "${2:-}" ]; then
  echo "$(date '+%F %T') play_kick $CH (direct)" >> "$LOG"
  exec /usr/bin/mpv "--force-media-title=https://kick.com/${CH}" "${MPV_ARGS[@]}" "$2" >> "$LOG" 2>&1
fi

echo "$(date '+%F %T') play_kick $CH" >> "$LOG"

exec streamlink "https://kick.com/${CH}" "1080p60,1080p,best" \
  --player mpv \
  --player-args "${MPV_ARGS[*]}" \
  --retry-streams 5 --retry-open 3 \
  >> "$LOG" 2>&1
