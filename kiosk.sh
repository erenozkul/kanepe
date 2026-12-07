#!/usr/bin/env bash
# TV Kiosk — display rendering layer.
# Launches Chromium fullscreen in kiosk mode and keeps it alive (restart loop).
# Started from labwc autostart (runs inside the Wayland session).
set -u

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROFILE="$DIR/chrome-profile"
LOG="$DIR/kiosk.log"
CONTROLLER="http://localhost:8080"

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-wayland-0}"

log() { echo "$(date '+%F %T') $*" >> "$LOG"; }

# Route audio to the TV (HDMI) and unmute. The 3.5mm jack is the system default
# otherwise, so the TV would get no sound. wireplumber persists the default,
# but we enforce it here so it survives sink renumbering / TV power cycles.
route_audio_hdmi() {
  local id
  id=$(wpctl status 2>/dev/null | grep -iE 'HDMI' | grep -oE '[0-9]+\.' | head -1 | tr -d '.')
  [ -z "$id" ] && { log "no HDMI sink found"; return; }
  wpctl set-default "$id" 2>/dev/null
  wpctl set-mute "$id" 0 2>/dev/null
  wpctl set-volume "$id" 0.85 2>/dev/null
  log "audio routed to HDMI sink $id"
}

read_url() {
  python3 - "$DIR/state.json" <<'PY' 2>/dev/null
import json, sys
try:
    print(json.load(open(sys.argv[1])).get("url") or "")
except Exception:
    print("")
PY
}

# Wait (briefly) for the controller so the default home page is servable.
for _ in $(seq 1 20); do
  curl -sf --max-time 2 "$CONTROLLER/healthz" >/dev/null 2>&1 && break
  sleep 1
done

log "kiosk launcher starting"

# Appliance look: suppress the default desktop chrome (panel + desktop icons).
# They are launched via lwrespawn (respawns child on exit), so kill the
# lwrespawn wrappers first, then the children. Retry briefly to win the race
# with the system autostart that may start them slightly after us.
suppress_desktop() {
  for _ in 1 2 3 4 5; do
    pkill -f "lwrespawn /usr/bin/pcmanfm-pi" 2>/dev/null
    pkill -f "lwrespawn /usr/bin/wf-panel-pi" 2>/dev/null
    pkill -x wf-panel-pi 2>/dev/null
    pkill -f "pcmanfm --desktop" 2>/dev/null
    sleep 1
  done
  log "desktop chrome suppressed"
}
suppress_desktop &
route_audio_hdmi

while true; do
  # Pause while the TV is off (the CEC power monitor sets this flag); this
  # keeps Chromium closed instead of relaunching it on a powered-off TV.
  while [ -f "$DIR/tv_off" ]; do sleep 2; done

  URL="$(read_url)"
  [ -z "$URL" ] && URL="$CONTROLLER/display"
  log "launching chromium -> $URL"

  # Clear stale singleton locks and crash flag so no 'restore pages' bubble.
  rm -f "$PROFILE/Singleton"* 2>/dev/null
  [ -f "$PROFILE/Default/Preferences" ] && \
    sed -i 's/"exit_type":"[^"]*"/"exit_type":"Normal"/' "$PROFILE/Default/Preferences" 2>/dev/null
  # No "Translate this page?" bubble: newer Chromium ignores
  # --disable-features=Translate, so switch it off in the profile prefs.
  python3 - "$PROFILE/Default/Preferences" <<'PY' 2>/dev/null
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d.setdefault("translate", {})["enabled"] = False
json.dump(d, open(p, "w"))
PY

  chromium \
    --ozone-platform=wayland \
    --kiosk \
    --start-fullscreen \
    --noerrdialogs \
    --disable-infobars \
    --disable-session-crashed-bubble \
    --hide-crash-restore-bubble \
    --no-first-run \
    --password-store=basic \
    --use-mock-keychain \
    --disable-features=Translate,TranslateUI \
    --autoplay-policy=no-user-gesture-required \
    --check-for-update-interval=31536000 \
    --remote-debugging-port=9222 \
    --remote-allow-origins=* \
    --user-data-dir="$PROFILE" \
    "$URL" >> "$LOG" 2>&1

  log "chromium exited (code $?), restarting in 3s"
  sleep 3
done
