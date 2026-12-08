#!/usr/bin/env bash
# TV power monitor — closes Chromium when the TV is turned off (HDMI-CEC) and
# shows the home /display screen when the TV is turned back on.
#
# Off  -> create tv_off flag + kill Chromium (kiosk.sh then waits, not relaunch)
# On   -> set state to /display + remove tv_off flag (kiosk.sh relaunches)
#
# Only acts on real ON<->OFF transitions, so restarting this service while the
# TV stays on does not interrupt what is playing.
set -u

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG="$DIR/tvpower.log"
# Use whichever Pi HDMI port the TV is plugged into: HDMI-A-N <-> /dev/cec(N-1).
CEC="/dev/cec0"
OUTPUT="HDMI-A-1"
detect_port() {
  local s n
  for s in /sys/class/drm/card*-HDMI-A-*/status; do
    [ "$(cat "$s" 2>/dev/null)" = connected ] || continue
    n="${s##*HDMI-A-}"; n="${n%%/*}"
    OUTPUT="HDMI-A-$n"
    if [ "$CEC" != "/dev/cec$((n - 1))" ]; then
      CEC="/dev/cec$((n - 1))"
      cec-ctl -d "$CEC" --playback >/dev/null 2>&1  # claim address on new port
    fi
    return
  done
}
detect_port
# TV-on shows /display (a Chromium dashboard) -> 4K. The controller switches to
# 1080p60 itself when a Kick channel starts (mpv) and back to 4K on home/URL.
MODE="3840x2160@30Hz"
DISPLAY_STATE='{"url": "http://localhost:8080/display", "label": "home", "ts": 0}'

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"

log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

# Force 1080p60. The 4K TV re-negotiates to its preferred 4K@30 on every power
# cycle, which makes 60fps content drop half its frames; reassert 60Hz here.
set_mode() {
  for _ in 1 2 3; do
    sleep 2
    wlr-randr --output "$OUTPUT" --mode "$MODE" >/dev/null 2>&1 && break
  done
  log "display set to $MODE"
}

# Claim a playback logical address so power-status queries are answered.
cec-ctl -d "$CEC" --playback >/dev/null 2>&1

# Declare the Pi as CEC active source so the TV forwards remote keys to us
# (needed for the remote listener). Also satisfies "TV on -> show the Pi".
assert_active_source() {
  cec-ctl -d "$CEC" --playback >/dev/null 2>&1
  # The address says which TV input (or receiver port) the Pi is on; the kernel
  # learns it from the TV's EDID. f.f.f.f = not known yet, so fall back to HDMI 1.
  local pa
  pa=$(cec-ctl -d "$CEC" 2>/dev/null | awk -F': *' '/Physical Address/ {print $2; exit}')
  case "$pa" in ""|f.f.f.f) pa=1.0.0.0 ;; esac
  cec-ctl -d "$CEC" --active-source phys-addr="$pa" >/dev/null 2>&1
  log "active source asserted ($pa)"
}

tv_state() {
  local s
  detect_port
  s=$(timeout 5 cec-ctl -d "$CEC" --to 0 --give-device-power-status 2>/dev/null \
        | grep -oiE "pwr-state: [a-z-]+" | awk '{print $2}')
  case "$s" in
    on)               echo on ;;
    standby|to-standby) echo off ;;
    *)                echo unknown ;;
  esac
}

go_off() {
  log "TV OFF -> closing players"
  touch "$DIR/tv_off"
  pkill -f "remote-debugging-port=9222" 2>/dev/null
  pkill -f "/usr/bin/mpv" 2>/dev/null
  pkill -f "streamlink https://kick.com" 2>/dev/null
}
go_on() {
  log "TV ON -> active source + 4K + show /display"
  set_mode
  assert_active_source
  printf '%s\n' "$DISPLAY_STATE" > "$DIR/state.json"
  rm -f "$DIR/tv_off"
  curl -s -m 3 -X POST http://localhost:8080/api/profile/ask >/dev/null 2>&1  # "Who's watching?"
}

# Initialise from current state WITHOUT firing the transition action, so a
# service restart mid-stream doesn't reset the screen.
last="$(tv_state)"
log "monitor start on $OUTPUT ($CEC), TV=$last"
if [ "$last" = "off" ]; then
  go_off   # starting with TV off: ensure players down
else
  rm -f "$DIR/tv_off"   # TV is on: a flag left from an earlier off/unplug is stale
  set_mode          # boot may come up at 4K@30
  assert_active_source  # enable remote-key forwarding
fi

miss=0
while true; do
  sleep 4
  st="$(tv_state)"
  if [ "$st" = "unknown" ]; then
    miss=$((miss + 1))
    # Sustained no-reply (deep standby / unplugged) counts as off.
    if [ "$miss" -ge 3 ]; then st="off"; else continue; fi
  else
    miss=0
  fi
  [ "$st" = "$last" ] && continue
  if [ "$st" = "off" ]; then go_off; else go_on; fi
  last="$st"
done
