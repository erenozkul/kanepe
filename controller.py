#!/usr/bin/env python3
"""Kanepe controller — remote control layer.

Exposes a small HTTP API (and a web UI) that drives a fullscreen Chromium
running in kiosk mode via the Chrome DevTools Protocol (CDP). Switching
content navigates the existing browser tab, so changes are instant and
seamless (no browser restart / black screen).

Layers:
  - HTTP API / web UI        (this process, systemd --user service)
  - CDP navigation           (talks to chromium on CDP_PORT)
  - State management         (state.json: what is currently displayed)
"""
import collections
import glob
import json
import os
import re
import shutil
import socket
import signal
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import websocket  # websocket-client

from auth import COOKIE, SESSION_TTL, Auth
from kick_auth import KickLogin

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE, "config.json")
STATE_PATH = os.path.join(BASE, "state.json")
MPV_SOCK = os.path.join(BASE, "mpv.sock")
PIP_TITLE = "pipcam"  # window title for the printer-cam PiP (labwc positions it)
PIP_MATCH = f"window_title {PIP_TITLE}"  # pgrep/pkill marker for the ffplay proc
PLAY_KICK = os.path.join(BASE, "play_kick.sh")
PROFILES_DIR = os.path.join(BASE, "profiles")   # profiles/<id>/: that profile's Kick session
DISPLAY_HTML = os.path.join(BASE, "display.html")  # the TV home screen
STRIP_HTML = os.path.join(BASE, "strip.html")
PIP_HTML = os.path.join(BASE, "pip.html")          # printer-cam picture-in-picture card      # in-stream channel cards
# Fonts installed for both Chromium (served here) and mpv's overlays (fontconfig).
FONT_DIR = os.path.expanduser("~/.local/share/fonts")
FONTS = {"SpaceGrotesk.ttf", "DMSans.ttf"}

DEFAULTS = {
    "home_url": "http://localhost:8080/display",
    "kick_player_base": "https://player.kick.com/",
    "kick_full_base": "https://kick.com/",
    "kick_use_full_site": False,
    "kick_use_mpv": True,
    "favorites": [],
    "ha_url": "",
    "ha_token": "",
    "ha_entities": [],  # [{entity_id, label, type}] shown on /display
    "display_output": "HDMI-A-1",
    "mode_video": "1920x1080@60Hz",   # Kick/mpv: smooth 60fps video
    "mode_static": "3840x2160@30Hz",  # dashboards/URLs: sharp 4K
    "port": 8080,
    "cdp_port": 9222,
    # 3D-printer camera picture-in-picture (shown over a Kick stream while the
    # printer is printing). Empty printer_host disables the whole feature.
    "printer_host": "",               # Moonraker/Klipper host, e.g. "printer.local"
    "printer_moonraker_port": 7125,
    "pip_enabled": True,              # master switch for the printer-cam PiP
    # /display dims to a clock-only night screen between these local times.
    "night_enabled": True,
    "night_start": "01:00",
    "night_end": "07:00",
    "lang": "en",                     # "en" | "tr": TV screens, mpv texts, alerts
    "auto_slide_idle": 20,            # /display: seconds idle before channels slide
    "auto_slide_step": 8,             # … and seconds between slides
    "notify_live": True,              # "X went live" toast on the TV
    "notify_print": True,             # "print finished/failed" on the TV + Home Assistant
    "quality": "auto",                # stream quality: "auto" (best) or e.g. "720p60"
    # Home Assistant notify targets for Pi health alerts ("persistent_notification"
    # = HA sidebar; "mobile_app_<phone>" = phone push).
    "ha_notify": ["persistent_notification"],
}

# Settings each profile keeps for itself; everything else is shared by the household.
# A profile without its own value for a key uses the shared (top-level) one.
PROFILE_KEYS = frozenset({
    "favorites", "lang", "home_url", "night_enabled", "night_start", "night_end",
    "auto_slide_idle", "auto_slide_step", "notify_live", "ha_entities", "ha_notify"})
PROFILE_COLORS = ["#16A34A", "#2563EB", "#DB2777", "#EA580C", "#7C3AED", "#0891B2"]

_lock = threading.Lock()


def _read_raw():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH) as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    return cfg


def _active(raw):
    profiles = raw.get("profiles") or []
    return next((p for p in profiles if p["id"] == raw.get("profile")),
                profiles[0] if profiles else None)


def _effective(raw):
    cfg = dict(raw)
    act = _active(raw)
    if act:
        cfg.update(act.get("settings") or {})
        cfg["profile"] = act["id"]
    return cfg


def _write_raw(raw):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(raw, f, indent=2)
    os.replace(tmp, CONFIG_PATH)


def load_config():
    """Effective config; on first run with profiles, the existing setup becomes profile 1
    (its Kick session moves into profiles/p1/)."""
    raw = _read_raw()
    if not raw.get("profiles"):
        raw["profiles"] = [{"id": "p1", "name": "Profil 1" if raw.get("lang") == "tr" else "Profile 1",
                            "color": PROFILE_COLORS[0], "settings": {}}]
        raw["profile"] = "p1"
        d = os.path.join(PROFILES_DIR, "p1")
        os.makedirs(d, exist_ok=True)
        for old in ("kick_cookies.json", "kick-login-profile"):
            if os.path.exists(os.path.join(BASE, old)):
                os.replace(os.path.join(BASE, old), os.path.join(d, old))
        if os.path.exists(CONFIG_PATH):
            _write_raw(raw)
    return _effective(raw)


CFG = load_config()
CDP_PORT = CFG["cdp_port"]
PORT = CFG["port"]

# Texts the controller itself puts on the TV (mpv) or sends as alerts. The
# web pages (display.html, strip.html, panel.html) carry their own strings.
STRINGS = {
    "en": {
        "viewers": "{n} viewers", "list_empty": "Nobody you follow is live right now",
        "list_head": "LIVE NOW · {n}", "watching": "WATCHING",
        "list_hint": "▲ ▼ select     OK switch     BACK close", "went_live": "{name} is live",
        "print_complete": "Print finished", "print_error": "Print failed",
        "print_cancelled": "Print cancelled", "took": "took {d}",
        "dur_h": "{h} h {m} min", "dur_m": "{m} min",
        "ha_test": "Test notification from Kanepe.",
        "alert_temp": "The Pi is running hot: {t}°C. Check its ventilation.",
        "alert_drops": "The stream stopped by itself {n} times in 15 minutes "
                       "(internet or Kick problem?).",
        "alert_remote": "The TV remote service (tv-kiosk-remote) is not running; "
                        "remote keys won't work on the TV.",
    },
    "tr": {
        "viewers": "{n} izleyici", "list_empty": "Takip ettiğin kimse şu an yayında değil",
        "list_head": "CANLI YAYINLAR · {n}", "watching": "İZLENİYOR",
        "list_hint": "▲ ▼ seç     OK geç     GERİ kapat", "went_live": "{name} yayına başladı",
        "print_complete": "Baskı bitti", "print_error": "Baskı durdu",
        "print_cancelled": "Baskı iptal edildi", "took": "{d} sürdü",
        "dur_h": "{h} sa {m} dk", "dur_m": "{m} dk",
        "ha_test": "Kanepe'den test bildirimi.",
        "alert_temp": "Pi çok ısındı: {t}°C. Havalandırmayı kontrol et.",
        "alert_drops": "Yayın son 15 dakikada {n} kez kendiliğinden kapandı "
                       "(internet ya da Kick sorunu olabilir).",
        "alert_remote": "TV kumanda servisi (tv-kiosk-remote) çalışmıyor; "
                        "kumanda tuşları TV'de çalışmaz.",
    },
}


def lang():
    return CFG.get("lang") if CFG.get("lang") in STRINGS else "en"


def T(key, **kw):
    return STRINGS[lang()].get(key, STRINGS["en"][key]).format(**kw)


def update_config(patch):
    """Merge patch into config.json (profile keys into the active profile) and reload CFG live."""
    global CFG
    with _lock:
        raw = _read_raw()
        act = _active(raw)
        for k, v in patch.items():
            if act and k in PROFILE_KEYS:
                act.setdefault("settings", {})[k] = v
            else:
                raw[k] = v
        _write_raw(raw)
        CFG = _effective(raw)
    return CFG


def profile_dir(pid=None):
    return os.path.join(PROFILES_DIR, pid or CFG.get("profile") or "p1")


def cookies_path():
    return os.path.join(profile_dir(), "kick_cookies.json")


def save_kick_cookies(session_token, kick_session, xsrf):
    """Write Kick session cookies (used by the followed-live API and the
    dormant full-site browser path). Refreshes login without SSH."""
    spec = [
        ("session_token", session_token, True),
        ("kick_session", kick_session, True),
        ("XSRF-TOKEN", xsrf, False),
    ]
    cookies = [
        {
            "name": n, "value": v.strip(), "domain": ".kick.com", "path": "/",
            "secure": True, "httpOnly": ho, "expires": 2000000000, "sameSite": "Lax",
        }
        for n, v, ho in spec if v and v.strip()
    ]
    if not cookies:
        return False
    path = cookies_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cookies, f, indent=2)
    os.replace(tmp, path)
    os.chmod(path, 0o600)
    return True


def read_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {"url": CFG["home_url"], "label": "home", "ts": 0}


def write_state(url, label, player="chromium", channel=None):
    with _lock:
        st = {
            "url": url,
            "label": label,
            "player": player,
            "channel": channel,
            "ts": int(time.time()),
        }
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(st, f)
        os.replace(tmp, STATE_PATH)
        return st


# ---------------------------------------------------------------------------
# mpv player layer (Kick channels): streamlink + mpv with V4L2 hardware decode,
# fullscreen on top of Chromium. Smooth 1080p60 at ~18% CPU (browser can't).
# ---------------------------------------------------------------------------
def connected_output():
    """The HDMI output the TV is actually plugged into (either Pi port works)."""
    for status in sorted(glob.glob("/sys/class/drm/card*-HDMI-A-*/status")):
        try:
            if open(status).read().strip() == "connected":
                return os.path.basename(os.path.dirname(status)).split("-", 1)[1]
        except OSError:
            pass
    return CFG["display_output"]


def set_display_mode(mode):
    """Switch the HDMI output resolution (4K@30 for dashboards, 1080p60 for video)."""
    if not mode:
        return
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    try:
        subprocess.run(
            ["wlr-randr", "--output", connected_output(), "--mode", mode],
            env=env, timeout=10,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception:  # noqa: BLE001
        pass


def mpv_running():
    # A live mpv answers on its socket; a file left by a crash/power cut doesn't.
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(1)
            s.connect(MPV_SOCK)
        return True
    except OSError:
        return False


def stop_mpv():
    for pat in ("/usr/bin/mpv", "streamlink https://kick.com"):
        subprocess.run(
            ["pkill", "-f", pat],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    try:
        os.remove(MPV_SOCK)
    except OSError:
        pass


_sl, _sl_lock = None, threading.Lock()


def _streamlink():
    """One Streamlink session for the controller's lifetime: starting streamlink
    afresh for every stream cost ~3 s of Python start-up; a warm session finds the
    stream in ~0.5 s. False if the library isn't installed (play_kick.sh falls back)."""
    global _sl
    with _sl_lock:
        if _sl is None:
            try:
                from streamlink import Streamlink
                _sl = Streamlink()
            except Exception:  # noqa: BLE001
                _sl = False
    return _sl


def _qkey(name):
    m = re.fullmatch(r"(\d+)p(\d+)?", name or "")
    return (int(m[1]), int(m[2] or 30)) if m else (0, 0)


def resolve_stream(channel, quality=None):
    """(HLS URL, chosen quality, available qualities best first) for the channel;
    (None, None, []) if offline or unknown. quality "auto" = best; a quality the
    channel lacks falls back to the best one below it."""
    sl = _streamlink()
    if not sl:
        return None, None, []
    try:
        streams = sl.streams(f"https://kick.com/{channel}")
    except Exception:  # noqa: BLE001
        return None, None, []
    names = sorted((n for n in streams if _qkey(n) != (0, 0)), key=_qkey, reverse=True)
    want = quality or CFG.get("quality") or "auto"
    if want in streams and want not in ("best", "worst"):
        chosen = want
    elif names and want != "auto":
        lower = [n for n in names if _qkey(n) <= _qkey(want)]
        chosen = lower[0] if lower else names[-1]
    else:
        chosen = names[0] if names else ("best" if "best" in streams else None)
    if not chosen:
        return None, None, names
    return getattr(streams[chosen], "url", None), chosen, names


_start_lock = threading.Lock()
_player = {"proc": None, "channel": None, "t": 0.0, "want": None, "quality": None, "qualities": []}
START_DEDUPE = 3.0   # s: a second request for the same channel (double tap) is ignored


def start_mpv(channel, quality=None):
    """Launch play_kick.sh, one at a time. Two launches close together used to both
    survive (each script's pkill ran before the other had started streamlink),
    leaving two players running."""
    with _start_lock:
        prev = _player["proc"]
        if (channel == _player["channel"] and quality == _player["want"] and prev
                and prev.poll() is None and time.monotonic() - _player["t"] < START_DEDUPE):
            return
        if prev and prev.poll() is None:
            try:
                os.killpg(prev.pid, signal.SIGTERM)   # its whole session: bash, streamlink, mpv
            except OSError:
                pass
        stop_mpv()
        url, chosen, names = resolve_stream(channel, quality)   # no URL -> play_kick.sh runs streamlink itself
        set_display_mode(CFG.get("mode_video"))  # 1080p60 for smooth video
        env = os.environ.copy()
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        env.setdefault("WAYLAND_DISPLAY", "wayland-0")
        _player.update(channel=channel, want=quality, quality=chosen, qualities=names,
                       t=time.monotonic(), proc=subprocess.Popen(
            ["bash", PLAY_KICK, channel] + ([url] if url else []),
            env=env,
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ))


def mpv_get(prop):
    """Query an mpv property over its IPC socket; None on failure."""
    if not os.path.exists(MPV_SOCK):
        return None
    try:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(2)
        s.connect(MPV_SOCK)
        s.sendall(
            json.dumps({"command": ["get_property", prop], "request_id": 1}).encode()
            + b"\n"
        )
        buf = b""
        deadline = time.time() + 2
        while time.time() < deadline:
            buf += s.recv(65536)
            for line in buf.split(b"\n"):
                if not line.strip():
                    continue
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if m.get("request_id") == 1 and m.get("error") == "success":
                    s.close()
                    return m.get("data")
        s.close()
    except (OSError, ValueError):
        return None
    return None


def mpv_resolution():
    h = mpv_get("height")
    w = mpv_get("width")
    if isinstance(h, int) and h > 0:
        return {"width": w or 0, "height": h, "label": f"{h}p"}
    return None


def mpv_command(cmd):
    """Send a command to mpv over its IPC socket (e.g. show-text)."""
    if not os.path.exists(MPV_SOCK):
        return False
    try:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(2)
        s.connect(MPV_SOCK)
        s.sendall(json.dumps({"command": cmd}).encode() + b"\n")
        s.close()
        return True
    except OSError:
        return False


def fmt_viewers(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    return f"{n/1000:.1f}B".replace(".0B", "B") if n >= 1000 else str(n)


def find_live(channel):
    with _home_lock:
        for c in _home_data.get("live", []):
            if c.get("channel") == channel:
                return dict(c)
    return None


INFO_SECS = 5
_info = {"until": 0.0, "n": 0}   # now-playing card on the strip window


def show_channel_info(item):
    """Now-playing card once the stream's video is up: on the strip window (same
    design as the channel list), else as an mpv OSD block."""
    if not item:
        return
    _info["n"] += 1
    n = _info["n"]

    def _do():
        for _ in range(24):  # wait up to ~12s for mpv + video
            if os.path.exists(MPV_SOCK) and isinstance(mpv_get("width"), int):
                break
            time.sleep(0.5)
        if n != _info["n"] or _ov["open"]:
            return   # another stream started meanwhile, or the list is up
        card = dict(item, quality=_player.get("quality") if _player.get("channel") == item.get("channel") else None)
        with _ov_lock:
            shown = (shutil.which("wlrctl") is not None
                     and cdp_eval("window.render&&render(%s)" % json.dumps(
                         {"mode": "now", "item": card, "lang": lang()}), timeout=3, port=STRIP_PORT) is True
                     and _strip_window("focus"))
            if shown:
                _info["until"] = time.time() + INFO_SECS
        if not shown:
            sub = " · ".join(x for x in (fmt_viewers(item.get("viewers")) and T("viewers", n=fmt_viewers(item.get("viewers"))),
                                         item.get("category"), card.get("quality")) if x)
            _osd_ass([_t("● ", 16, RED, FONT_H, 1) + _t(_cut(item.get("name") or item.get("channel"), 30), 20, WHITE, FONT_H, 1),
                      _t(sub, 12, GRAY), _t(_cut(item.get("title"), 70), 12, GRAY)], INFO_SECS * 1000)
            return
        time.sleep(INFO_SECS)
        with _ov_lock:
            if n == _info["n"] and not _ov["open"]:
                _strip_window("minimize")
            _info["until"] = 0.0

    threading.Thread(target=_do, daemon=True).start()


# ---------------------------------------------------------------------------
# In-stream overlays drawn by mpv: the channel list (short OK) and the "went
# live" toast. mpv covers Chromium while a stream plays, so these can't be HTML.
# They go through show-text with ASS tags: --vo=dmabuf-wayland never draws
# osd-overlay layers, only the regular OSD. One text block, no images or per-item positions.
# ---------------------------------------------------------------------------
OV_ROWS = 6                 # channel rows visible at once
OV_IDLE = 10                # seconds without a key before the list closes
_ov = {"open": False, "sel": 0, "t": 0.0}
_ov_lock = threading.Lock()
FONT_H, FONT_B = "Space Grotesk", "DM Sans"
WHITE, GRAY, RED = "&HFCFAF8&", "&HB8A394&", "&H481DE1&"   # ASS colours are BGR


def _ass(t):
    # user text: no ASS tags, no ${property} expansion
    return (t or "").replace("\\", "/").replace("{", "(").replace("}", ")") \
                    .replace("\n", " ").replace("$", "$$")


def _cut(t, n):
    t = t or ""
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _t(text, size, color=WHITE, font=FONT_B, bold=0, alpha="00"):
    return f"{{\\fn{font}\\fs{size}\\b{bold}\\1c{color}\\1a&H{alpha}&}}{_ass(text)}"


def _osd_ass(lines, ms, an=1):
    """Show ASS lines via show-text (lines=None clears)."""
    if not lines:
        return mpv_command(["show-text", "", 1])
    return mpv_command(["expand-properties", "show-text",
                        "${osd-ass-cc/0}" + f"{{\\an{an}}}" + "\\N".join(lines), ms])


def _render_list():
    with _home_lock:
        live = list(_home_data.get("live", []))
    cur = read_state().get("channel")
    ms = (OV_IDLE + 2) * 1000
    if not live:
        return _osd_ass([_t(T("list_empty"), 18)], ms)
    sel = _ov["sel"] = max(0, min(_ov["sel"], len(live) - 1))
    start = max(0, min(sel - OV_ROWS // 2, len(live) - OV_ROWS))
    out = [_t(T("list_head", n=len(live)), 11, GRAY, FONT_H, 1)]
    for idx in range(start, min(start + OV_ROWS, len(live))):
        c, on = live[idx], idx == sel
        # leading spaces get trimmed, so unselected rows keep a transparent arrow
        row = (_t("▶  ", 17, RED, FONT_H, 1, "00" if on else "FF")
               + _t(_cut(c.get("name") or c["channel"], 22), 17, RED if on else WHITE, FONT_H, 1)
               + _t(f"   {fmt_viewers(c.get('viewers'))}   {_cut(c.get('category'), 30)}", 12, GRAY))
        if c["channel"] == cur:
            row += _t("   " + T("watching"), 10, RED, FONT_H, 1)
        out.append(row)
        if on and c.get("title"):
            out.append(_t("▶  ", 17, RED, FONT_H, 1, "FF") + _t(_cut(c["title"], 70), 11, GRAY))
    out.append(_t(T("list_hint"), 10, GRAY))
    return _osd_ass(out, ms)


# Card strip: a second Chromium window (strip.html, title "chanstrip") that
# labwc keeps above mpv at the bottom of the screen and starts minimized. It
# stays running; wlrctl un-minimizes / minimizes it (a cold start is ~3 s).
# Without wlrctl or while it is starting, the show-text list above is used.
STRIP_PORT = 9223
STRIP_TITLE = "chanstrip"
STRIP_PROFILE = os.path.join(BASE, "strip-profile")
_strip_launched = 0.0


def _wl_env():
    env = os.environ.copy()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    return env


def ensure_strip():
    """Start the (minimized) strip window if it isn't running."""
    global _strip_launched
    if not shutil.which("wlrctl") or time.time() - _strip_launched < 30 \
            or _page_target(STRIP_PORT):
        return
    _strip_launched = time.time()
    prefs = os.path.join(STRIP_PROFILE, "Default", "Preferences")
    os.makedirs(os.path.dirname(prefs), exist_ok=True)
    if not os.path.exists(prefs):  # no translate bubble (the flag is ignored)
        with open(prefs, "w") as f:
            json.dump({"translate": {"enabled": False}}, f)
    subprocess.Popen(
        ["chromium", "--ozone-platform=wayland", f"--user-data-dir={STRIP_PROFILE}",
         "--app=http://localhost:8080/strip", "--no-first-run", "--noerrdialogs",
         "--password-store=basic", "--disable-features=Translate,TranslateUI",
         f"--remote-debugging-port={STRIP_PORT}", "--remote-allow-origins=*"],
        env=_wl_env(), start_new_session=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _strip_window(action):
    """action: focus (show) | minimize (hide)."""
    try:
        return subprocess.run(["wlrctl", "toplevel", action, f"title:{STRIP_TITLE}"],
                              env=_wl_env(), timeout=3, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _render_strip():
    with _home_lock:
        live = list(_home_data.get("live", []))
    _ov["sel"] = max(0, min(_ov["sel"], len(live) - 1))
    state = {"live": live, "sel": _ov["sel"], "cur": read_state().get("channel"), "lang": lang(),
             "row": _ov.get("row", "cards"), "qsel": _ov.get("qsel", 0),
             "qualities": _player.get("qualities") or [], "quality": CFG.get("quality") or "auto"}
    return cdp_eval("window.render&&render(%s)" % json.dumps(state), timeout=3,
                    port=STRIP_PORT) is True


def list_open():
    """Open the in-stream channel list with the cursor on the current channel."""
    with _home_lock:
        chans = [c["channel"] for c in _home_data.get("live", [])]
    cur = read_state().get("channel")
    with _ov_lock:
        _info["n"] += 1   # the list replaces a now-playing card
        _info["until"] = 0.0
        qs = ["auto"] + (_player.get("qualities") or [])
        _ov.update(open=True, t=time.time(), sel=chans.index(cur) if cur in chans else 0, row="cards",
                   qsel=qs.index(CFG.get("quality")) if CFG.get("quality") in qs else 0)
        _ov["strip"] = (shutil.which("wlrctl") is not None and _render_strip()
                        and _strip_window("focus"))
        if not _ov["strip"]:
            _render_list()
            ensure_strip()


def list_close():
    with _ov_lock:
        _ov["open"] = False
        if _ov.get("strip"):
            _strip_window("minimize")
        else:
            _osd_ass(None, 0)


def list_move(d):
    with _ov_lock:
        if _ov.get("row") == "q":
            _ov["qsel"] = max(0, min(_ov.get("qsel", 0) + d, len(_player.get("qualities") or [])))
        else:
            _ov["sel"] += d
        _ov["t"] = time.time()
        if _ov.get("strip"):
            _render_strip()
        else:
            _render_list()


def list_row(row):
    """▲ to the quality row (only on the card strip, when qualities are known), ▼ back."""
    with _ov_lock:
        if row == "q" and not (_ov.get("strip") and _player.get("qualities")):
            return
        _ov["row"] = row
        _ov["t"] = time.time()
        if _ov.get("strip"):
            _render_strip()


def list_pick():
    with _home_lock:
        live = list(_home_data.get("live", []))
    with _ov_lock:
        sel = _ov["sel"]
        if _ov.get("row") == "q":
            qs = ["auto"] + (_player.get("qualities") or [])
            q = qs[max(0, min(_ov.get("qsel", 0), len(qs) - 1))]
        else:
            q = None
    list_close()
    if q:
        set_quality(q)
        return
    if 0 <= sel < len(live) and live[sel]["channel"] != read_state().get("channel"):
        _switch_channel(live[sel]["channel"])


def _list_watcher():
    warmed = 0.0
    while True:
        time.sleep(1)
        if _ov["open"] and (time.time() - _ov["t"] > OV_IDLE or not mpv_running()):
            list_close()
        elif not _ov["open"] and mpv_running():
            ensure_strip()   # warm it up while watching, so OK opens it instantly
            if time.time() - warmed > 15 and time.time() > _info["until"]:   # pre-load while hidden
                warmed = time.time()
                with _ov_lock:
                    if not _ov["open"]:
                        _render_strip()


def notify_went_live(c):
    """A followed channel went live: toast over the stream (the /display page
    shows its own toast from /home_data events). Skipped while the list is
    open: both share mpv's single show-text slot."""
    if not mpv_running() or _ov["open"] or not CFG.get("notify_live", True):
        return
    _osd_ass([_t("● ", 16, RED, FONT_H, 1)
              + _t(T("went_live", name=_cut(c.get('name') or c['channel'], 26)), 16, WHITE, FONT_H, 1),
              _t(_cut(c.get("category"), 40), 11, GRAY)], 8000, an=9)


def _dur(sec):
    m = round((sec or 0) / 60)
    return T("dur_h", h=m // 60, m=m % 60) if m >= 60 else T("dur_m", m=m)


def notify_print_done(ps):
    """A print ended: toast on the TV (home screen or over the stream) and a
    message to the Home Assistant notify targets."""
    if not CFG.get("notify_print", True):
        return
    state = ps.get("state")
    name = re.sub(r"\.gcode$", "", os.path.basename(ps.get("filename") or ""), flags=re.I)
    head = T("print_" + state)
    sub = " · ".join(x for x in (name, T("took", d=_dur(ps.get("elapsed"))) if state == "complete" else "") if x)
    with _home_lock:   # the /display page shows events as toasts
        _home_data["events"].append({"ts": int(time.time()), "kind": "print", "state": state,
                                     "t1": head, "t2": sub})
        del _home_data["events"][:-10]
    if mpv_running() and not _ov["open"] and not pip_running():   # the PiP card says it itself
        ok = state == "complete"
        _osd_ass([_t("✓ " if ok else "✕ ", 16, "&H5EC522&" if ok else RED, FONT_H, 1)
                  + _t(head, 16, WHITE, FONT_H, 1), _t(_cut(sub, 44), 11, GRAY)], 10000, an=9)
    threading.Thread(target=ha_notify, args=(f"print:{time.time()}", f"{head}: {sub}" if sub else head),
                     daemon=True).start()


# ---------------------------------------------------------------------------
# CDP navigation layer
# ---------------------------------------------------------------------------
def _page_target(port=None):
    """Return webSocketDebuggerUrl of the active page target, or None."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port or CDP_PORT}/json", timeout=3
        ) as r:
            targets = json.load(r)
    except Exception:
        return None
    pages = [
        t
        for t in targets
        if t.get("type") == "page" and t.get("webSocketDebuggerUrl")
    ]
    return pages[0]["webSocketDebuggerUrl"] if pages else None


def cdp_navigate(url):
    """Navigate the live kiosk tab to url. Returns (ok, detail).

    The command is delivered over the page target's websocket. Chromium
    processes Page.navigate on receipt; we drain any reply briefly but do not
    depend on it (some builds don't emit a reply frame for this client).
    """
    ws_url = _page_target()
    if not ws_url:
        return False, "chromium CDP not reachable (browser not up yet?)"
    try:
        ws = websocket.create_connection(ws_url, timeout=5, suppress_origin=True)
        try:
            ws.send(
                json.dumps(
                    {"id": 1, "method": "Page.navigate", "params": {"url": url}}
                )
            )
            ws.settimeout(1.0)
            try:
                ws.recv()
            except Exception:  # noqa: BLE001  reply frame is optional
                pass
        finally:
            ws.close()
        return True, "navigated"
    except Exception as e:  # noqa: BLE001
        return False, f"cdp error: {e}"


def cdp_eval(expr, timeout=6, user_gesture=False, port=None):
    """Evaluate a JS expression in the live page; return its value or None."""
    ws_url = _page_target(port)
    if not ws_url:
        return None
    try:
        ws = websocket.create_connection(ws_url, timeout=timeout, suppress_origin=True)
        try:
            ws.send(
                json.dumps(
                    {
                        "id": 1,
                        "method": "Runtime.evaluate",
                        "params": {
                            "expression": expr,
                            "returnByValue": True,
                            "userGesture": user_gesture,
                        },
                    }
                )
            )
            ws.settimeout(timeout)
            while True:
                m = json.loads(ws.recv())
                if m.get("id") == 1:
                    r = m.get("result", {})
                    if "exceptionDetails" in r:
                        return None
                    return r.get("result", {}).get("value")
        finally:
            ws.close()
    except Exception:  # noqa: BLE001
        return None


_KEYMAP = {
    "ArrowUp": 38, "ArrowDown": 40, "ArrowLeft": 37, "ArrowRight": 39,
    "Enter": 13,
}


_input_ws = None
_input_lock = threading.Lock()


def _input_conn():
    """Cached CDP websocket for key injection (avoids per-key reconnect lag).
    Survives same-tab navigations; reconnects only if the target is gone."""
    global _input_ws
    if _input_ws is not None:
        return _input_ws
    ws_url = _page_target()
    if not ws_url:
        return None
    _input_ws = websocket.create_connection(ws_url, timeout=5, suppress_origin=True)
    _input_ws.settimeout(3)
    return _input_ws


def cdp_key(keyname):
    """Dispatch a keydown into the live page so /display can navigate. Fast
    (reuses one websocket)."""
    if keyname not in _KEYMAP:
        return False
    code = _KEYMAP[keyname]
    msg = json.dumps({
        "id": 1, "method": "Input.dispatchKeyEvent",
        "params": {
            "type": "keyDown", "key": keyname, "code": keyname,
            "windowsVirtualKeyCode": code, "nativeVirtualKeyCode": code,
        },
    })
    with _input_lock:
        global _input_ws
        for _ in range(2):  # one retry if the cached socket went stale
            try:
                ws = _input_conn()
                if ws is None:
                    return False
                ws.send(msg)
                try:
                    while json.loads(ws.recv()).get("id") != 1:
                        pass
                except Exception:  # noqa: BLE001
                    pass
                return True
            except Exception:  # noqa: BLE001
                try:
                    _input_ws.close()
                except Exception:  # noqa: BLE001
                    pass
                _input_ws = None
        return False


# --- Full-site Kick: clean fullscreen view + self-healing -----------------
# Kick's embed caps at 720p; the full site (logged in) reaches 1080p but shows
# chat/header. We fullscreen the bare <video> for a clean kiosk view, which
# also signals a large player size so adaptive streaming serves higher quality.
_APPLY_KICK_JS = """(()=>{
  const v=document.querySelector('video');
  if(!v||!v.videoHeight) return 'no-video';
  try{ v.muted=false; v.volume=1; }catch(e){}
  if(!document.fullscreenElement){
    try{ (v.closest('[class*=player i]')||v).requestFullscreen(); return 'applied'; }
    catch(e){ return 'fs-failed:'+e; }
  }
  return 'ok';
})()"""


def _is_kick_full(url):
    return bool(url) and "kick.com/" in url and "player.kick.com" not in url


def apply_kick_view():
    """Ensure the live full-site Kick page is unmuted + fullscreen. One attempt."""
    return cdp_eval(_APPLY_KICK_JS, user_gesture=True)


def apply_kick_view_until_ready(timeout=25):
    """Poll until the video is playing, then apply the clean fullscreen view."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = apply_kick_view()
        if r in ("applied", "ok"):
            return True
        time.sleep(1.5)
    return False


def _kick_watcher():
    """Self-heal: keep full-site Kick pages unmuted + fullscreen (covers crash
    restarts where chromium relaunches with the URL but no fullscreen)."""
    while True:
        time.sleep(6)
        try:
            if _is_kick_full(browser_current_url()):
                apply_kick_view()
        except Exception:  # noqa: BLE001
            pass


def video_resolution():
    """Resolution of whatever is playing: mpv (Kick) first, else Chromium."""
    r = mpv_resolution()
    if r:
        return r
    val = cdp_eval(
        "(()=>{const v=document.querySelector('video');"
        "return v&&v.videoHeight?(v.videoWidth+'x'+v.videoHeight):'';})()"
    )
    if not val or "x" not in val:
        return None
    try:
        w, h = (int(x) for x in val.split("x"))
    except ValueError:
        return None
    return {"width": w, "height": h, "label": f"{h}p"}


def hide_cursor_soon():
    """Inject a cursor-hiding style into the live page (for arbitrary web URLs;
    /display already hides it in CSS). Retries briefly until the page is ready."""
    js = (
        "(()=>{var s=document.getElementById('__nocur');if(s)return 'ok';"
        "s=document.createElement('style');s.id='__nocur';"
        "s.textContent='*{cursor:none!important}';"
        "(document.head||document.documentElement).appendChild(s);return 'set';})()"
    )
    for _ in range(8):
        time.sleep(1.5)
        if cdp_eval(js) in ("set", "ok"):
            return


def show_loading(channel):
    """Show the /display loading screen (behind mpv) so a zap/open shows the
    channel's card instead of the dashboard during the buffering gap."""
    cdp_eval("window.showLoading&&window.showLoading(%s)" % json.dumps(channel))


def browser_current_url():
    """Live URL currently shown by the browser, or None if browser is down."""
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{CDP_PORT}/json", timeout=3
        ) as r:
            targets = json.load(r)
    except Exception:
        return None
    pages = [t for t in targets if t.get("type") == "page"]
    return pages[0].get("url") if pages else None


def browser_up():
    return _page_target() is not None


# ---------------------------------------------------------------------------
# High-level actions
# ---------------------------------------------------------------------------
def action_open_url(url):
    if not url:
        return 400, {"ok": False, "error": "missing url"}
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    stop_mpv()  # leave Kick playback if active
    stop_pip()  # printer-cam PiP only lives over a stream
    _pip_reset_override()
    set_display_mode(CFG.get("mode_video"))  # 1080p for web content (only /display stays 4K)
    ok, detail = cdp_navigate(url)
    threading.Thread(target=hide_cursor_soon, daemon=True).start()
    write_state(url, "url")  # persist even if browser not up yet (restore on launch)
    code = 200 if ok else 503
    return code, {"ok": ok, "url": url, "detail": detail}


def action_open_kick(channel):
    if not channel:
        return 400, {"ok": False, "error": "missing channel"}
    channel = channel.strip().lstrip("@/").lower()
    if CFG.get("kick_use_mpv"):
        # Native player: streamlink + mpv (hardware decode, smooth 1080p).
        # Chromium stays on /display as a backdrop (it shows a loading overlay
        # while mpv buffers). Only navigate it there if it's on another page —
        # avoids a disruptive reload that would wipe the overlay.
        if "/display" not in (browser_current_url() or ""):
            cdp_navigate(CFG["home_url"])
        show_loading(channel)
        start_mpv(channel)
        write_state(CFG["home_url"], f"kick:{channel}", player="mpv", channel=channel)
        show_channel_info(find_live(channel) or {"channel": channel})
        return 200, {
            "ok": True,
            "channel": channel,
            "player": "mpv",
            "detail": "launching mpv (hw-decoded 1080p)",
        }
    if CFG.get("kick_use_full_site"):
        # Full site (logged in) -> up to 1080p; cleaned via fullscreen below.
        url = CFG["kick_full_base"].rstrip("/") + "/" + urllib.parse.quote(channel)
    else:
        # Embed: autoplay with sound (autoplay policy relaxed in kiosk.sh).
        base = CFG["kick_player_base"].rstrip("/") + "/" + urllib.parse.quote(channel)
        sep = "&" if "?" in base else "?"
        url = base + sep + "autoplay=true&muted=false"
    ok, detail = cdp_navigate(url)
    write_state(url, f"kick:{channel}")
    if ok and CFG.get("kick_use_full_site"):
        threading.Thread(
            target=apply_kick_view_until_ready, daemon=True
        ).start()
    code = 200 if ok else 503
    return code, {"ok": ok, "channel": channel, "url": url, "detail": detail}


def action_open_live(i):
    """Open the i-th currently-live followed channel (same order as /home_data
    live + the /display list). Lets a static dashboard slot map to a dynamic
    channel without templated service-call data."""
    try:
        idx = int(i)
    except (TypeError, ValueError):
        return 400, {"ok": False, "error": "bad index"}
    with _home_lock:
        live = list(_home_data.get("live", []))
    if idx < 0 or idx >= len(live):
        return 404, {"ok": False, "error": "no live channel at index", "index": idx}
    return action_open_kick(live[idx].get("channel", ""))


_REMOTE_KEYS = {
    "up": "ArrowUp", "down": "ArrowDown",
    "left": "ArrowLeft", "right": "ArrowRight", "ok": "Enter",
}


def _zap(direction):
    """While a Kick stream plays, jump to the prev/next LIVE followed channel."""
    with _home_lock:
        chans = [c["channel"] for c in _home_data.get("live", [])]
    if not chans:
        return None
    cur = read_state().get("channel")
    idx = (chans.index(cur) + direction) % len(chans) if cur in chans else 0
    return _switch_channel(chans[idx])


def set_quality(q):
    """Remember the quality and, if a Kick stream is playing, restart it with it."""
    same = q == (CFG.get("quality") or "auto")
    update_config({"quality": q})
    st = read_state()
    ch = st.get("channel") if st.get("player") == "mpv" and mpv_running() else None
    if ch and not (same and _player.get("channel") == ch and _player.get("want") in (q, None)):
        show_loading(ch)
        start_mpv(ch, q)
        show_channel_info(find_live(ch) or {"channel": ch})
    return ch


def action_quality(p):
    q = str(p.get("quality") or "")
    if not re.fullmatch(QUALITY_RE, q):
        return 400, {"ok": False, "error": "invalid quality"}
    return 200, {"ok": True, "quality": q, "restarted": set_quality(q)}


def _switch_channel(newch):
    show_loading(newch)  # cover the gap with a loading screen, not the dashboard
    start_mpv(newch)
    write_state(CFG["home_url"], f"kick:{newch}", player="mpv", channel=newch)
    show_channel_info(find_live(newch) or {"channel": newch})
    return newch


def action_remote_key(key):
    """TV-remote (CEC) key. Back -> home. While watching: up/down zap channels.
    On /display: drive the live-list selection."""
    key = (key or "").lower()
    if key in ("pip", "pip_toggle"):  # long-press OK toggles the printer-cam PiP
        return action_pip_toggle()
    watching = mpv_running()
    if watching and _ov["open"]:  # channel list open over the stream
        if key in ("back", "exit", "return"):
            list_close()
        elif key == "left":
            list_move(-1)
        elif key == "right":
            list_move(1)
        elif key in ("up", "down"):
            if _ov.get("strip"):   # card strip: ▲ quality row, ▼ cards
                list_row("q" if key == "up" else "cards")
            else:                  # vertical OSD list
                list_move(-1 if key == "up" else 1)
        elif key == "ok":
            list_pick()
        return 200, {"ok": True, "key": key, "action": "list"}
    if key in ("back", "exit", "return"):
        action_go_home()
        return 200, {"ok": True, "key": key, "action": "go_home"}
    if watching:  # watching a stream -> zap / channel list
        if key in ("up", "left"):
            return 200, {"ok": True, "key": key, "zap": _zap(-1)}
        if key in ("down", "right"):
            return 200, {"ok": True, "key": key, "zap": _zap(1)}
        if key == "ok":
            list_open()
            return 200, {"ok": True, "key": key, "action": "list_open"}
        return 200, {"ok": True, "key": key, "action": "ignored"}
    if key in _REMOTE_KEYS:  # on /display
        cdp_key(_REMOTE_KEYS[key])
        return 200, {"ok": True, "key": key}
    return 400, {"ok": False, "error": "unknown key"}


def action_go_home():
    stop_mpv()  # leave Kick playback if active
    stop_pip()  # printer-cam PiP only lives over a stream
    _pip_reset_override()
    set_display_mode(CFG.get("mode_static"))  # 4K for the dashboard
    url = CFG["home_url"]
    ok, detail = cdp_navigate(url)
    write_state(url, "home")
    code = 200 if ok else 503
    return code, {"ok": ok, "url": url, "detail": detail}


def action_status():
    st = read_state()
    res = video_resolution()
    with _home_lock:
        sys = dict(_home_data.get("sys") or {})
        live = list(_home_data.get("live", []))
        printer = dict(_home_data.get("printer") or {})
    return 200, {
        "ok": True,
        "browser_up": browser_up(),
        "player": st.get("player", "chromium"),
        "mpv_active": mpv_running(),
        "live_url": browser_current_url(),
        "resolution": res["label"] if res else None,
        "video": res,
        "current": st,
        "channel": st.get("channel"),
        "cpu": sys.get("cpu"),
        "temp": sys.get("temp"),
        "mem": sys.get("mem"),
        "printer_state": printer.get("state"),
        "printer_printing": bool(printer.get("printing")),
        "printer_file": printer.get("filename"),
        "pip_active": pip_running(),
        "live_count": len(live),
        "live_channels": ", ".join(c.get("channel", "") for c in live),
        "live": [
            {
                "channel": c.get("channel"),
                "viewers": c.get("viewers"),
                "category": c.get("category"),
                "title": c.get("title"),
            }
            for c in live
        ],
        "config": {
            "home_url": CFG["home_url"],
            "kick_player_base": CFG["kick_player_base"],
        },
    }


# ---------------------------------------------------------------------------
# Control panel API (/api/*). The page itself is panel.html.
# ---------------------------------------------------------------------------
AUTH = Auth(os.path.join(BASE, "auth.json"))
LOGS = ("kiosk", "mpv", "tvpower")   # <name>.log files in BASE the panel can show
TV_OFF_FLAG = os.path.join(BASE, "tv_off")


class _Bad(ValueError):
    pass


def _hhmm(v):
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v)):
        raise _Bad
    return str(v)


def _int(lo, hi):
    def f(v):
        v = int(v)
        if not lo <= v <= hi:
            raise _Bad
        return v
    return f


def _bool(v):
    if isinstance(v, bool):
        return v
    return str(v).lower() in ("1", "true", "on", "yes")


def _url(v):
    v = str(v or "").strip()
    if v and not re.match(r"https?://[^\s]+$", v):
        raise _Bad
    return v[:400]


def _choice(*opts):
    def f(v):
        if v not in opts:
            raise _Bad
        return v
    return f


QUALITY_RE = r"auto|\d{3,4}p(\d{2})?"


def _quality(v):
    if not re.fullmatch(QUALITY_RE, str(v)):
        raise _Bad
    return str(v)


def _host(v):
    v = str(v or "").strip()
    if v and not re.fullmatch(r"[A-Za-z0-9.\-]{1,253}", v):
        raise _Bad
    return v


def _list(pattern):
    def f(v):
        items = v if isinstance(v, list) else str(v or "").replace("\n", ",").split(",")
        items = [str(x).strip() for x in items if str(x).strip()]
        if any(not re.fullmatch(pattern, x) for x in items):
            raise _Bad
        return items[:50]
    return f


def _entities(v):
    out = []
    for e in v if isinstance(v, list) else []:
        eid = str(e.get("entity_id", "")).strip()
        if not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", eid):
            raise _Bad
        out.append({"entity_id": eid, "label": str(e.get("label", ""))[:30],
                    "type": str(e.get("type", ""))[:20]})
    return out[:12]


SETTINGS = {
    "lang": _choice("tr", "en"),
    "home_url": _url,
    "night_enabled": _bool, "night_start": _hhmm, "night_end": _hhmm,
    "auto_slide_idle": _int(5, 600), "auto_slide_step": _int(3, 120),
    "notify_live": _bool, "notify_print": _bool,
    "quality": _quality,
    "favorites": _list(r"[A-Za-z0-9_\-]{1,40}"),
    "ha_url": _url, "ha_token": lambda v: str(v or "").strip()[:800],
    "ha_notify": _list(r"[a-z0-9_]{1,80}"), "ha_entities": _entities,
    "printer_host": _host, "pip_enabled": _bool,
}
SECRET_SETTINGS = {"ha_token"}   # write-only: the panel only learns whether it is set


def public_settings():
    s = {k: CFG.get(k) for k in SETTINGS if k not in SECRET_SETTINGS}
    s["ha_token_set"] = bool(CFG.get("ha_token"))
    return s


def action_settings(params):
    patch, bad = {}, []
    for k, v in params.items():
        if k not in SETTINGS or (k in SECRET_SETTINGS and v == ""):
            continue  # unknown key, or a secret left blank = keep it
        try:
            patch[k] = SETTINGS[k](v)
        except (ValueError, TypeError, AttributeError):
            bad.append(k)
    if bad:
        return 400, {"ok": False, "error": "invalid", "fields": bad}
    if patch:
        update_config(patch)
        if any(k.startswith("ha_") for k in patch):   # show new sensors now, not in 60 s
            threading.Thread(target=_refresh_ha, daemon=True).start()
    return 200, {"ok": True, "settings": public_settings()}


def _refresh_ha():
    data = fetch_ha()
    with _home_lock:
        _home_data["ha"] = data


def _ha_get(path):
    """GET {ha_url}{path} -> (None, json) or (error response, None)."""
    base = (CFG.get("ha_url") or "").rstrip("/")
    token = CFG.get("ha_token")
    if not base or not token:
        return (400, {"ok": False, "error": "not configured"}), None
    try:
        req = urllib.request.Request(f"{base}{path}", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return None, json.load(r)
    except Exception as e:  # noqa: BLE001
        return (502, {"ok": False, "error": str(e)[:200]}), None


def action_ha_notify_targets():
    """notify.* services Home Assistant offers, for the panel's target picker."""
    err, services = _ha_get("/api/services")
    if err:
        return err
    out = [{"id": "persistent_notification", "name": "Home Assistant"}]
    for d in services:
        if d.get("domain") != "notify":
            continue
        for sid in d.get("services") or {}:
            # send_message is the entity-based API; persistent_notification is listed above
            if sid in ("send_message", "persistent_notification"):
                continue
            # HA's own names read "Send a notification via mobile_app_x"; the slug says more
            name = sid[len("mobile_app_"):] if sid.startswith("mobile_app_") else sid
            out.append({"id": sid, "name": name.replace("_", " "), "mobile": sid.startswith("mobile_app_")})
    return 200, {"ok": True, "targets": out}


def action_ha_entities():
    """Sensors Home Assistant knows, for the panel's sensor picker."""
    err, states = _ha_get("/api/states")
    if err:
        return err
    out = []
    for d in states:
        eid = d.get("entity_id", "")
        if eid.split(".")[0] not in ("sensor", "binary_sensor"):
            continue
        a = d.get("attributes", {})
        out.append({"entity_id": eid, "name": a.get("friendly_name") or eid, "state": d.get("state"),
                    "unit": a.get("unit_of_measurement", ""), "device_class": a.get("device_class", "")})
    out.sort(key=lambda e: e["name"].lower())
    return 200, {"ok": True, "entities": out}


def _run(cmd, timeout=6):
    try:
        r = subprocess.run(cmd, env=_wl_env(), capture_output=True, text=True, timeout=timeout)
        return r.returncode == 0, r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False, ""


def _cec_dev():
    n = connected_output().rsplit("-", 1)[-1]
    return f"/dev/cec{int(n) - 1}" if n.isdigit() else "/dev/cec0"


def tv_volume():
    """Pi audio output (HDMI sink) volume: {"level": 0..100, "muted": bool}."""
    ok, out = _run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
    m = re.search(r"([\d.]+)", out) if ok else None
    return {"level": round(float(m.group(1)) * 100), "muted": "MUTED" in out} if m else None


def action_tv(action):
    if action in ("vol_up", "vol_down", "mute"):
        args = {"vol_up": ["set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"],
                "vol_down": ["set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"],
                "mute": ["set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]}[action]
        ok, _ = _run(["wpctl", *args])
    elif action in ("on", "off"):
        ok, _ = _run(["cec-ctl", "-d", _cec_dev(), "--to", "0",
                      "--image-view-on" if action == "on" else "--standby"], timeout=10)
    else:
        return 400, {"ok": False, "error": "unknown action"}
    return (200 if ok else 500), {"ok": ok, "volume": tv_volume()}


def _services():
    def state(*cmd):
        return _run(["systemctl", *cmd], timeout=4)[1].strip() or "unknown"
    return {
        "controller": "active",
        "power": state("--user", "is-active", "tv-kiosk-power"),
        "remote": state("is-active", "tv-kiosk-remote"),
        "browser": "active" if browser_up() else "inactive",
    }


def action_system(action):
    if action == "restart_browser":
        _run(["pkill", "-f", f"remote-debugging-port={CDP_PORT}"])  # kiosk.sh relaunches it
    elif action == "restart_controller":
        threading.Timer(0.5, lambda: os._exit(0)).start()            # systemd restarts us
    else:
        return 400, {"ok": False, "error": "unknown action"}
    return 200, {"ok": True}


def action_logs(name):
    if name not in LOGS:
        return 404, {"ok": False, "error": "unknown log"}
    try:
        with open(os.path.join(BASE, name + ".log"), errors="replace") as f:
            lines = collections.deque(f, maxlen=200)
    except FileNotFoundError:
        lines = []
    return 200, {"ok": True, "name": name, "lines": [l.rstrip("\n") for l in lines]}


def action_ha_test():
    n = ha_notify(f"test-{time.time()}", T("ha_test"))
    return (200 if n else 502), {"ok": bool(n), "sent": n}


def action_panel(sid=None):
    st = read_state()
    ch = st.get("channel") if st.get("player") == "mpv" and mpv_running() else None
    with _home_lock:
        live = list(_home_data.get("live", []))
        sys_ = dict(_home_data.get("sys") or {})
        printer = dict(_home_data.get("printer") or {})
    res = video_resolution()
    return 200, {
        "ok": True,
        "now": {"channel": ch, "item": find_live(ch) if ch else None,
                "label": st.get("label"), "url": st.get("url")},
        "quality": {"pref": CFG.get("quality") or "auto",
                    "current": _player.get("quality") if ch and _player.get("channel") == ch else None,
                    "options": (_player.get("qualities") or []) if ch and _player.get("channel") == ch else []},
        "tv": {"on": not os.path.exists(TV_OFF_FLAG), "output": connected_output(),
               "resolution": res["label"] if res else None, "volume": tv_volume(),
               "pip": pip_running(), "printer": bool(_printer_host())},
        "live": live,
        "settings": public_settings(),
        "profiles": profiles_public(), "profile": CFG.get("profile"),
        "kick": {"logged_in": _kick_bearer() is not None, "login": KICK.status()},
        "sys": sys_, "printer": printer, "services": _services(), "logs": list(LOGS),
        "security": {"api_key": AUTH.api_key_info(), "sessions": AUTH.sessions(sid),
                     "password_changed": AUTH.data.get("password_changed")},
    }


# -- Kick sign-in (see kick_auth.py) ------------------------------------------
def _kick_token_works(tok):
    req = urllib.request.Request(
        "https://kick.com/api/v2/channels/followed?cursor=0",
        headers={"User-Agent": _UA, "Authorization": f"Bearer {tok}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def _refresh_live():
    live = fetch_live_followed()
    with _home_lock:
        _home_data["live"] = live or []


def _kick_login_done(ck):
    save_kick_cookies(ck.get("session_token", ""), ck.get("kick_session", ""), ck.get("XSRF-TOKEN", ""))
    threading.Thread(target=_refresh_live, daemon=True).start()


def _new_kick_login():   # each profile signs in with its own browser profile
    return KickLogin(os.path.join(profile_dir(), "kick-login-profile"), _kick_token_works,
                     _kick_login_done, env=_wl_env())


KICK = _new_kick_login()


def action_kick_cookies(params):
    """Manual fallback: paste cookies copied from a browser."""
    ok = save_kick_cookies(params.get("session_token", ""), params.get("kick_session", ""),
                           params.get("xsrf", "") or params.get("XSRF-TOKEN", ""))
    ok = ok and _kick_token_works(_kick_bearer() or "")
    if ok:
        _refresh_live()
    return (200 if ok else 400), {"ok": ok}


def action_kick_logout():
    KICK.stop()
    if os.path.exists(cookies_path()):
        os.remove(cookies_path())
    shutil.rmtree(os.path.join(profile_dir(), "kick-login-profile"), ignore_errors=True)
    with _home_lock:
        _home_data["live"] = []
    return 200, {"ok": True}


def home_data():
    with _home_lock:
        data = dict(_home_data)
    data["night"] = {"enabled": CFG.get("night_enabled", True),
                     "start": CFG.get("night_start"), "end": CFG.get("night_end")}
    data["auto_slide"] = {"idle": CFG.get("auto_slide_idle", 20), "step": CFG.get("auto_slide_step", 8)}
    data["notify_live"] = CFG.get("notify_live", True)
    data["lang"] = lang()
    data["profiles"] = profiles_public()
    data["profile"] = CFG.get("profile")
    data["pick"] = _pick_pending and len(data["profiles"]) > 1   # TV shows "Who's watching?"
    return data


# -- Profiles -----------------------------------------------------------------
_profile_gen = 0   # bumped on every switch, so pollers drop the old profile's state
# Ask "Who's watching?" after the Pi boots (not on a mere controller restart) and when the TV turns on.
try:
    _pick_pending = float(open("/proc/uptime").read().split()[0]) < 300
except (OSError, ValueError):
    _pick_pending = False


def profiles_public():
    return [{"id": p["id"], "name": p["name"], "color": p.get("color") or PROFILE_COLORS[0]}
            for p in CFG.get("profiles") or []]


def switch_profile(pid):
    global KICK, _profile_gen, _pick_pending
    if not any(p["id"] == pid for p in CFG.get("profiles") or []):
        return 404, {"ok": False, "error": "no such profile"}
    _pick_pending = False
    if pid != CFG.get("profile"):
        KICK.stop()
        update_config({"profile": pid})
        KICK = _new_kick_login()
        _profile_gen += 1
        with _home_lock:
            _home_data.update(live=[], events=[], ha=[])
        threading.Thread(target=_refresh_live, daemon=True).start()
        threading.Thread(target=_refresh_ha, daemon=True).start()
    return 200, {"ok": True, "profile": pid}


def action_profile_save(p):
    """Create (no id) or rename/recolour a profile."""
    name = str(p.get("name") or "").strip()[:24]
    color = p.get("color") if p.get("color") in PROFILE_COLORS else None
    if not name:
        return 400, {"ok": False, "error": "name required", "fields": ["name"]}
    profiles = [dict(x) for x in CFG.get("profiles") or []]
    if p.get("id"):
        hit = next((x for x in profiles if x["id"] == p["id"]), None)
        if not hit:
            return 404, {"ok": False, "error": "no such profile"}
        hit["name"] = name
        hit["color"] = color or hit.get("color")
    else:
        if len(profiles) >= 8:
            return 400, {"ok": False, "error": "too many profiles"}
        n = 1
        while any(x["id"] == f"p{n}" for x in profiles):
            n += 1
        profiles.append({"id": f"p{n}", "name": name, "settings": {"favorites": []},
                         "color": color or PROFILE_COLORS[len(profiles) % len(PROFILE_COLORS)]})
    update_config({"profiles": profiles})
    return 200, {"ok": True, "profiles": profiles_public()}


def action_profile_delete(p):
    pid = p.get("id")
    profiles = [x for x in CFG.get("profiles") or [] if x["id"] != pid]
    if len(profiles) == len(CFG.get("profiles") or []):
        return 404, {"ok": False, "error": "no such profile"}
    if not profiles:
        return 400, {"ok": False, "error": "last profile"}
    if pid == CFG.get("profile"):
        switch_profile(profiles[0]["id"])
    update_config({"profiles": profiles})
    shutil.rmtree(profile_dir(pid), ignore_errors=True)   # its Kick session
    return 200, {"ok": True, "profiles": profiles_public()}


def action_profile_ask():
    global _pick_pending
    _pick_pending = True
    return 200, {"ok": True}


# ---------------------------------------------------------------------------
# HTTP layer
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Home dashboard data: weather (Open-Meteo + IP geolocation) and live status
# of favorite Kick channels (Kick API v2). Polled server-side and cached; the
# /display page fetches /home_data (same-origin, no CORS).
# ---------------------------------------------------------------------------
_UA = (
    "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
)
_home_lock = threading.Lock()
_home_data = {"weather": None, "live": [], "ha": [], "sys": None, "printer": None,
              "events": []}  # events: recent "went live" notices for the toast
_geo = {}



def _get_json(url, ua=False, timeout=10):
    headers = {"User-Agent": _UA} if ua else {}
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _kick_bearer():
    """The logged-in Kick session token (from kick_cookies.json), URL-decoded."""
    try:
        for c in json.load(open(cookies_path())):
            if c["name"] == "session_token":
                return urllib.parse.unquote(c["value"])
    except Exception:  # noqa: BLE001
        return None
    return None


def fetch_live_followed():
    """Live channels among the ones the logged-in user follows, most viewers first."""
    f = fetch_followed()
    if f is None:
        return None
    live = [c for c in f if c["live"]]
    live.sort(key=lambda x: -x["viewers"])
    return live


def fetch_followed():
    """Every channel the logged-in user follows (paginated); None if Kick is unreachable."""
    token = _kick_bearer()
    if not token:
        return None
    headers = {
        "User-Agent": _UA,
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    out, cursor, pages = [], 0, 0
    while pages < 25:  # cap ~125 follows
        try:
            req = urllib.request.Request(
                f"https://kick.com/api/v2/channels/followed?cursor={cursor}",
                headers=headers,
            )
            with urllib.request.urlopen(req, timeout=12) as r:
                d = json.load(r)
        except Exception:  # noqa: BLE001
            return out or None
        for c in d.get("channels", []):
            out.append({
                    "live": bool(c.get("is_live")),
                    "channel": c.get("channel_slug"),
                    "name": c.get("user_username") or c.get("channel_slug"),
                    "viewers": c.get("viewer_count") or 0,
                    "title": (c.get("session_title") or "")[:200],
                    "category": c.get("category_name"),
                    "avatar": c.get("profile_picture"),
                    "thumb": "https://web.kick.com/api/v1/channels/%s/thumbnail.jpeg?height=720"
                             % c.get("channel_id") if c.get("channel_id") else None,
            })
        nc = d.get("nextCursor")
        if not nc or nc == cursor:
            break
        cursor, pages = nc, pages + 1
    return out


def action_kick_followed():
    """Followed channels, for the panel's favourites picker."""
    if not _kick_bearer():
        return 400, {"ok": False, "error": "not signed in"}
    f = fetch_followed()
    if f is None:
        return 502, {"ok": False, "error": "kick unreachable"}
    f = [{"channel": c["channel"], "name": c["name"], "avatar": c["avatar"], "live": c["live"]}
         for c in f if c["channel"]]
    f.sort(key=lambda c: (c["name"] or "").lower())
    return 200, {"ok": True, "channels": f}


def fetch_weather():
    global _geo
    try:
        if not _geo:
            _geo = _get_json(
                "http://ip-api.com/json?fields=city,lat,lon", timeout=8
            )
        lat, lon = _geo["lat"], _geo["lon"]
        w = _get_json(
            "https://api.open-meteo.com/v1/forecast?latitude="
            f"{lat}&longitude={lon}&current=temperature_2m,weather_code"
            "&daily=temperature_2m_max,temperature_2m_min"
            "&timezone=auto&forecast_days=1",
            timeout=10,
        )
        cur, daily = w["current"], w["daily"]
        return {
            "city": _geo.get("city", ""),
            "temp": round(cur["temperature_2m"]),
            "code": int(cur["weather_code"]),
            "hi": round(daily["temperature_2m_max"][0]),
            "lo": round(daily["temperature_2m_min"][0]),
        }
    except Exception:  # noqa: BLE001
        return None


def _followed_poller():
    seen = None  # channels live at the previous poll; None until the first one
    gen = None
    while True:
        if gen != _profile_gen:   # another profile: its follows are not "newly live"
            gen, seen = _profile_gen, None
        live = fetch_live_followed()
        if gen != _profile_gen:
            continue
        if live is not None:  # keep previous list on transient failure
            now = {c["channel"] for c in live}
            new = [c for c in live if seen is not None and c["channel"] not in seen]
            seen = now
            with _home_lock:
                _home_data["live"] = live
                for c in new:
                    _home_data["events"].append({"ts": int(time.time()), **c})
                del _home_data["events"][:-10]
            for c in new:
                notify_went_live(c)
        time.sleep(60)


def _weather_poller():
    while True:
        w = fetch_weather()
        if w:
            with _home_lock:
                _home_data["weather"] = w
        time.sleep(900)


def fetch_ha():
    """Fetch the configured Home Assistant entity states for the dashboard."""
    base = (CFG.get("ha_url") or "").rstrip("/")
    token = CFG.get("ha_token")
    ents = CFG.get("ha_entities") or []
    if not base or not token or not ents:
        return []
    out = []
    for e in ents:
        eid = e.get("entity_id")
        if not eid:
            continue
        try:
            req = urllib.request.Request(
                f"{base}/api/states/{eid}",
                headers={"Authorization": f"Bearer {token}"},
            )
            with urllib.request.urlopen(req, timeout=8) as r:
                d = json.load(r)
            a = d.get("attributes", {})
            out.append({
                "label": e.get("label") or a.get("friendly_name") or eid,
                "state": d.get("state"),
                "unit": a.get("unit_of_measurement", ""),
                "type": e.get("type", ""),
            })
        except Exception:  # noqa: BLE001
            pass
    return out


def _ha_poller():
    while True:
        if CFG.get("ha_entities"):
            data = fetch_ha()
            with _home_lock:
                _home_data["ha"] = data
        time.sleep(60)


def _read_cpu_times():
    """Return (idle, total) jiffies from the aggregate line of /proc/stat."""
    try:
        with open("/proc/stat") as f:
            parts = f.readline().split()
        vals = [int(x) for x in parts[1:]]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)  # idle + iowait
        return idle, sum(vals)
    except Exception:  # noqa: BLE001
        return None


def _read_cpu_temp():
    """CPU temperature in °C from the thermal zone sysfs node."""
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return round(int(f.read().strip()) / 1000.0, 1)
    except Exception:  # noqa: BLE001
        return None


def _read_mem_pct():
    """Used memory percentage from /proc/meminfo (MemTotal vs MemAvailable)."""
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, _, v = line.partition(":")
                info[k] = int(v.split()[0])  # kB
        total = info.get("MemTotal", 0)
        avail = info.get("MemAvailable", info.get("MemFree", 0))
        if total:
            return round((total - avail) * 100.0 / total)
    except Exception:  # noqa: BLE001
        pass
    return None


def _sys_poller():
    """Poll Pi vitals (CPU %, CPU temp, RAM %) for the /display dashboard."""
    prev = _read_cpu_times()
    while True:
        time.sleep(5)
        cpu = None
        cur = _read_cpu_times()
        if prev and cur:
            d_idle = cur[0] - prev[0]
            d_total = cur[1] - prev[1]
            if d_total > 0:
                cpu = round((1.0 - d_idle / d_total) * 100)
        prev = cur or prev
        data = {
            "cpu": cpu,
            "temp": _read_cpu_temp(),
            "mem": _read_mem_pct(),
        }
        with _home_lock:
            _home_data["sys"] = data


# ---------------------------------------------------------------------------
# 3D-printer camera picture-in-picture
#
# Two small windows on TOP of the fullscreen Kick stream, top-right corner:
# ffplay (title "pipcam") plays the printer's MJPEG webcam, and a Chromium
# --app bar under it (pip.html, title "pipinfo") shows progress, time left,
# layer and temperatures. labwc's window rules (rc.xml, matched on the titles)
# size and pin them. ffplay, not mpv: mpv freezes on the first frame of this
# uStreamer multipart MJPEG; not Chromium either: its <img> decode costs ~90%
# of a core vs ~40% for ffplay,
# which is all demux + MJPEG decode of the 640x480 ~15 fps feed (scaling/fps filters
# don't help; only a lower camera frame rate would). The PiP appears while a Kick stream plays and
# the printer is printing/paused, stays PIP_DONE_SECS after the print ends to
# show how it ended; a TV-remote long-press on OK force-toggles it.
# ---------------------------------------------------------------------------
PIP_PROFILE = os.path.join(BASE, "pip-profile")
PIP_DONE_SECS = 30
ACTIVE_PRINT = ("printing", "paused")
_pip_lock = threading.Lock()
_pip_override = None   # None = auto (follow printer state); True/False = forced
_pip_cam_url = None    # MJPEG stream URL, discovered from Moonraker once
_pip_done_until = 0.0  # keep the card up after a print ends, showing the result
_file_meta = {}        # filename -> slicer metadata (estimated_time, layer_count)


def _printer_host():
    return (CFG.get("printer_host") or "").strip()


def _moonraker_url(path):
    h = _printer_host()
    if not h:
        return None
    return f"http://{h}:{CFG.get('printer_moonraker_port', 7125)}{path}"


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _file_metadata(name):
    """Slicer metadata of the file being printed (cached for the current file)."""
    if name and name not in _file_meta:
        try:
            m = _get_json(_moonraker_url("/server/files/metadata?filename="
                                         + urllib.parse.quote(name)), timeout=5)["result"]
        except (KeyError, TypeError, ValueError, OSError):
            return {}
        _file_meta.clear()
        _file_meta[name] = {"est": _num(m.get("estimated_time")), "layers": _num(m.get("layer_count"))}
    return _file_meta.get(name, {})


def fetch_printer_state():
    """Moonraker -> {printing, state, filename, progress, elapsed, left, layer,
    layers, nozzle, bed} or None on error."""
    url = _moonraker_url("/printer/objects/query?print_stats&display_status"
                         "&virtual_sdcard&extruder&heater_bed")
    if not url:
        return None
    try:
        st = _get_json(url, timeout=5)["result"]["status"]
        ps = st["print_stats"]
    except (KeyError, TypeError, ValueError, OSError):
        return None
    state, name = ps.get("state", ""), ps.get("filename", "")
    meta = _file_metadata(name) if state in ACTIVE_PRINT + ("complete",) else {}
    # M73 progress from the slicer when it sends it, else the file position
    prog = _num((st.get("display_status") or {}).get("progress")) or \
        _num((st.get("virtual_sdcard") or {}).get("progress")) or 0.0
    elapsed = _num(ps.get("print_duration")) or 0.0
    left = None
    if state in ACTIVE_PRINT:
        if prog >= 0.05 and elapsed:   # extrapolate once the start-up phase is over
            left = elapsed / prog - elapsed
        elif meta.get("est"):
            left = meta["est"] - elapsed
        left = max(0, int(left)) if left is not None else None
    info = ps.get("info") or {}

    def temp(obj):
        o = st.get(obj) or {}
        return [round(_num(o.get("temperature")) or 0), round(_num(o.get("target")) or 0)]

    return {"printing": state == "printing", "state": state, "filename": name,
            "progress": round(prog, 4), "elapsed": int(elapsed), "left": left,
            "layer": _num(info.get("current_layer")),
            "layers": _num(info.get("total_layer")) or meta.get("layers"),
            "nozzle": temp("extruder"), "bed": temp("heater_bed")}


def fetch_cam_url():
    """The printer webcam MJPEG stream URL (cached). Moonraker reports it as a
    root-relative path served by nginx on port 80, not on the Moonraker port."""
    global _pip_cam_url
    if _pip_cam_url:
        return _pip_cam_url
    h = _printer_host()
    if not h:
        return None
    stream = "/webcam/?action=stream"
    url = _moonraker_url("/server/webcams/list")
    try:
        cams = _get_json(url, timeout=5)["result"]["webcams"]
        if cams:
            stream = cams[0].get("stream_url") or stream
    except (KeyError, TypeError, ValueError, OSError, IndexError):
        pass
    _pip_cam_url = stream if stream.startswith("http") else f"http://{h}{stream}"
    return _pip_cam_url


def action_printer():
    """State for pip.html, which polls it."""
    with _home_lock:
        ps = dict(_home_data.get("printer") or {})
    return 200, {"ok": True, "printer": ps, "cam": fetch_cam_url(), "lang": lang()}


def _running(pattern):
    return subprocess.run(["pgrep", "-f", pattern], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def pip_running():
    return _running(PIP_MATCH)


def start_pip():
    url = fetch_cam_url()
    if not url:
        return
    if not pip_running():
        subprocess.Popen(
            ["/usr/bin/ffplay", "-loglevel", "quiet", "-window_title", PIP_TITLE,
             "-noborder", "-x", "480", "-y", "360", "-an",
             "-fflags", "nobuffer", "-flags", "low_delay", url],
            env=_wl_env(), start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if _running(f"user-data-dir={PIP_PROFILE}") or not shutil.which("chromium"):
        return
    prefs = os.path.join(PIP_PROFILE, "Default", "Preferences")
    os.makedirs(os.path.dirname(prefs), exist_ok=True)
    if not os.path.exists(prefs):  # no translate bubble (the flag is ignored)
        with open(prefs, "w") as f:
            json.dump({"translate": {"enabled": False}}, f)
    subprocess.Popen(
        ["chromium", "--ozone-platform=wayland", f"--user-data-dir={PIP_PROFILE}",
         "--app=http://localhost:8080/pip", "--no-first-run", "--noerrdialogs",
         "--password-store=basic", "--disable-features=Translate,TranslateUI"],
        env=_wl_env(), start_new_session=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def stop_pip():
    for pattern in (PIP_MATCH, f"user-data-dir={PIP_PROFILE}"):
        subprocess.run(["pkill", "-f", pattern],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _pip_reset_override():
    global _pip_override
    with _pip_lock:
        _pip_override = None


def _print_active(ps):
    return bool(ps and ps.get("state") in ACTIVE_PRINT)


def _desired_pip(active):
    """Should the PiP be visible right now?"""
    if not CFG.get("pip_enabled", True) or not _printer_host():
        return False
    if not mpv_running():          # only ever shown over a live Kick stream
        return False
    with _pip_lock:
        ov = _pip_override
    if ov is not None:
        return ov                  # user forced on/off this watching session
    return active or time.time() < _pip_done_until   # auto: follow the printer


def _reconcile_pip(active):
    want = _desired_pip(active)
    if want and not pip_running():
        start_pip()
    elif not want and pip_running():
        stop_pip()


def action_pip_toggle():
    """Force-show / force-hide the printer-cam PiP (TV-remote long-press OK)."""
    if not _printer_host():
        return 200, {"ok": False, "error": "no printer configured"}
    global _pip_override
    showing = pip_running()
    with _pip_lock:
        _pip_override = not showing
    with _home_lock:
        ps = _home_data.get("printer")
    _reconcile_pip(_print_active(ps))
    return 200, {"ok": True, "pip": not showing}


def _printer_poller():
    """Poll Moonraker for print state and reconcile the PiP visibility."""
    global _pip_done_until
    was_active = False
    while True:
        try:
            ps = fetch_printer_state()
            with _home_lock:
                _home_data["printer"] = ps
            active = _print_active(ps)
            if was_active and ps and ps.get("state") in ("complete", "cancelled", "error"):
                _pip_done_until = time.time() + PIP_DONE_SECS   # show how it ended
                notify_print_done(ps)
            if ps is not None:
                was_active = active
            _reconcile_pip(active)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(8)


PANEL_HTML = os.path.join(BASE, "panel.html")
STATIC = os.path.join(BASE, "static")   # PWA manifest, service worker, icons
_CTYPES = {".png": "image/png", ".webmanifest": "application/manifest+json",
           ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}

# Reachable without signing in: the panel shell (it shows the login screen),
# its static files, fonts, health and the sign-in endpoints themselves.
PUBLIC = {"/", "/remote", "/admin", "/settings", "/healthz", "/sw.js",
          "/api/auth/state", "/api/auth/login", "/api/auth/setup"}
PUBLIC_PREFIX = ("/fonts/", "/static/")
# Browser-session requests must carry "X-TVK: 1" (a cross-site page cannot set
# it), except plain page / image loads that only read.
NO_CSRF_HEADER = {"/display", "/strip", "/pip", "/api/kick/frame"}

# Old flat endpoints, used by Home Assistant rest_command, the TV pages and
# the remote listener. GET (query string) and POST (JSON) both work.
LEGACY = {
    "/open_url": lambda p: action_open_url(p.get("url", "")),
    "/open_kick": lambda p: action_open_kick(p.get("channel") or p.get("channel_name", "")),
    "/open_live": lambda p: action_open_live(p.get("i", p.get("index"))),
    "/go_home": lambda p: action_go_home(),
    "/remote_key": lambda p: action_remote_key(p.get("key", "")),
    "/pip_toggle": lambda p: action_pip_toggle(),
    "/status": lambda p: action_status(),
    "/get_status": lambda p: action_status(),
    "/api/status": lambda p: action_status(),
    "/home_data": lambda p: (200, home_data()),
}

API = {
    ("GET", "/api/panel"): lambda h, p: action_panel(h.sid),
    ("POST", "/api/settings"): lambda h, p: action_settings(p),
    ("POST", "/api/tv"): lambda h, p: action_tv(p.get("action", "")),
    ("POST", "/api/system"): lambda h, p: action_system(p.get("action", "")),
    ("GET", "/api/logs"): lambda h, p: action_logs(p.get("name", "")),
    ("POST", "/api/ha_test"): lambda h, p: action_ha_test(),
    ("GET", "/api/ha/entities"): lambda h, p: action_ha_entities(),
    ("GET", "/api/ha/notify"): lambda h, p: action_ha_notify_targets(),
    ("POST", "/api/password"): lambda h, p: h.change_password(p),
    ("POST", "/api/api_key"): lambda h, p: (200, {"ok": True, "key": AUTH.new_api_key()}),
    ("POST", "/api/sessions/revoke"): lambda h, p: h.revoke(p),
    ("POST", "/api/auth/logout"): lambda h, p: h.logout(),
    ("POST", "/api/kick/start"): lambda h, p: (KICK.start(), (200, {"ok": True}))[1],
    ("POST", "/api/kick/stop"): lambda h, p: (KICK.stop(), (200, {"ok": True}))[1],
    ("GET", "/api/kick/state"): lambda h, p: (200, {"ok": True, **KICK.status(),
                                                    "logged_in": _kick_bearer() is not None}),
    ("POST", "/api/kick/input"): lambda h, p: (200, {"ok": KICK.input(p)}),
    ("POST", "/api/kick/cookies"): lambda h, p: action_kick_cookies(p),
    ("POST", "/api/kick/logout"): lambda h, p: action_kick_logout(),
    ("GET", "/api/kick/followed"): lambda h, p: action_kick_followed(),
    ("POST", "/api/quality"): lambda h, p: action_quality(p),
    ("GET", "/api/printer"): lambda h, p: action_printer(),
    ("POST", "/api/profile/switch"): lambda h, p: switch_profile(p.get("id")),
    ("POST", "/api/profile/save"): lambda h, p: action_profile_save(p),
    ("POST", "/api/profile/delete"): lambda h, p: action_profile_delete(p),
    ("POST", "/api/profile/ask"): lambda h, p: action_profile_ask(),
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    sid = None

    def log_message(self, *a):  # quiet
        pass

    def _send(self, code, payload, ctype="application/json", headers=None):
        if isinstance(payload, bytes):
            body = payload
        elif ctype == "application/json":
            body = json.dumps(payload).encode()
        else:
            body = payload.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path, ctype, cache="no-cache"):
        try:
            with open(path, "rb") as f:
                return self._send(200, f.read(), ctype, {"Cache-Control": cache})
        except FileNotFoundError:
            return self._send(404, {"ok": False, "error": "not found"})

    def _params(self):
        # merge query string + JSON body
        parsed = urllib.parse.urlparse(self.path)
        params = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            raw = self.rfile.read(min(length, 1 << 20))
            try:
                body = json.loads(raw)
                if isinstance(body, dict):
                    params.update(body)
            except (json.JSONDecodeError, ValueError):
                params.update({k: v[0] for k, v in urllib.parse.parse_qs(raw.decode()).items()})
        return parsed.path, params

    # -- who is asking ---------------------------------------------------------
    def _ip(self):
        return self.client_address[0]

    def _cookie(self, name):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return None

    def _who(self):
        """local | open | api | session | None (not signed in)."""
        ip = self._ip()
        if ip in ("127.0.0.1", "::1") or ip.startswith("::ffff:127."):
            return "local"          # the TV pages, remote listener, strip window
        if not AUTH.has_password():
            return "open"           # first run: until a password is set, as before
        h = self.headers.get("Authorization") or ""
        key = h[7:].strip() if h.lower().startswith("bearer ") else self.headers.get("X-API-Key")
        if key and AUTH.api_key_ok(key):
            return "api"
        self.sid = AUTH.session_id(self._cookie(COOKIE))
        return "session" if self.sid else None

    def _session_cookie(self, tok, max_age=SESSION_TTL):
        return {"Set-Cookie": f"{COOKIE}={tok}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax"}

    # -- auth endpoints --------------------------------------------------------
    def _auth_state(self):
        who = self._who()
        return self._send(200, {"ok": True, "has_password": AUTH.has_password(),
                                "authed": who is not None and who != "open", "lang": lang()})

    def _login(self, params, setup=False):
        ip = self._ip()
        if setup:
            if AUTH.has_password():
                return self._send(409, {"ok": False, "error": "already set"})
            if not AUTH.set_password(params.get("password", "")):
                return self._send(400, {"ok": False, "error": "too short"})
        else:
            if not AUTH.login_allowed(ip):
                return self._send(429, {"ok": False, "error": "wait"})
            if not AUTH.check_password(params.get("password", "")):
                AUTH.login_failed(ip)
                return self._send(401, {"ok": False, "error": "wrong password"})
            AUTH.login_ok(ip)
        tok = AUTH.new_session(self.headers.get("User-Agent"))
        return self._send(200, {"ok": True}, headers=self._session_cookie(tok))

    def change_password(self, p):
        if not AUTH.check_password(p.get("current", "")):
            AUTH.login_failed(self._ip())
            return 403, {"ok": False, "error": "wrong password"}
        if not AUTH.set_password(p.get("new", "")):
            return 400, {"ok": False, "error": "too short"}
        AUTH.revoke(None, keep=self.sid)  # sign out every other device
        return 200, {"ok": True}

    def revoke(self, p):
        if p.get("all"):
            AUTH.revoke(None, keep=self.sid)
        elif p.get("id"):
            AUTH.revoke(str(p["id"])[:12])
        return 200, {"ok": True, "sessions": AUTH.sessions(self.sid)}

    def logout(self):
        if self.sid:
            AUTH.revoke(self.sid[:12])
        return 200, {"ok": True}

    # -- routing -----------------------------------------------------------------
    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def _route(self, method):
        path, params = self._params()
        if path in PUBLIC or path.startswith(PUBLIC_PREFIX):
            return self._public(method, path, params)
        who = self._who()
        if who is None:
            return self._send(401, {"ok": False, "error": "sign in required"})
        if who == "session" and path not in NO_CSRF_HEADER and self.headers.get("X-TVK") != "1":
            return self._send(403, {"ok": False, "error": "missing X-TVK header"})
        if method == "GET" and path in ("/display", "/strip", "/pip"):
            return self._file({"/display": DISPLAY_HTML, "/strip": STRIP_HTML, "/pip": PIP_HTML}[path],
                              "text/html; charset=utf-8")
        if method == "GET" and path == "/api/kick/frame":
            frame = KICK.get_frame()
            return (self._send(200, frame, "image/jpeg", {"Cache-Control": "no-store"}) if frame
                    else self._send(204, b"", "image/jpeg"))
        route = API.get((method, path))
        if route:
            res = route(self, params)
            headers = self._session_cookie("", 0) if path == "/api/auth/logout" else None
            return self._send(*res, headers=headers)
        if path in LEGACY:
            return self._send(*LEGACY[path](params))
        return self._send(404, {"ok": False, "error": "not found"})

    def _public(self, method, path, params):
        if path == "/healthz":
            return self._send(200, {"ok": True})
        if path == "/api/auth/state":
            return self._auth_state()
        if method == "POST" and path in ("/api/auth/login", "/api/auth/setup"):
            return self._login(params, setup=path.endswith("setup"))
        if path.startswith("/fonts/"):
            name = os.path.basename(path)
            if name not in FONTS:
                return self._send(404, {"ok": False, "error": "not found"})
            return self._file(os.path.join(FONT_DIR, name), "font/ttf", "max-age=604800")
        if path.startswith("/static/") or path == "/sw.js":
            name = os.path.basename(path)  # sw.js lives in static/ but must be served at / for scope
            f = os.path.join(STATIC, name)
            ext = os.path.splitext(name)[1]
            if ext not in _CTYPES or not os.path.isfile(f):
                return self._send(404, {"ok": False, "error": "not found"})
            return self._file(f, _CTYPES[ext])
        if method == "GET":   # "/", "/remote", "/admin", "/settings": the panel
            return self._file(PANEL_HTML, "text/html; charset=utf-8")
        return self._send(405, {"ok": False, "error": "method not allowed"})


def _stream_launching():
    """The player we launched is alive but mpv isn't answering yet (starting, e.g. a zap)."""
    p = _player["proc"]
    if p is not None and p.poll() is None:
        return True
    return subprocess.run(
        ["pgrep", "-f", r"play_kick\.sh|streamlink https://kick\.com"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode == 0


def _mpv_watcher():
    """A stream that ends by itself (streamer offline, network) leaves the TV
    on the 1080p backdrop: go back to the 4K home screen and forget the channel
    so a reboot doesn't try to reopen it. User actions (Back, open_url) already
    change the state themselves, so only the 'still mpv' case is handled."""
    was = False
    reconnects = []
    while True:
        time.sleep(3)
        now = mpv_running()
        if (was and not now and not _stream_launching()
                and read_state().get("player") == "mpv"):
            ch = read_state().get("channel")
            reconnects = [t for t in reconnects if time.time() - t < 120]
            if ch and len(reconnects) < 2 and resolve_stream(ch)[0]:   # network blip, still live
                reconnects.append(time.time())
                note_stream_drop()
                start_mpv(ch)
                was = False
                continue
            set_display_mode(CFG.get("mode_static"))
            cdp_eval("(()=>{var l=document.getElementById('loading');"
                     "if(l)l.classList.remove('show');})()")
            write_state(CFG["home_url"], "home")
            note_stream_drop()
        was = now


# ---------------------------------------------------------------------------
# Pi health alerts -> Home Assistant (sidebar and/or phone push)
# ---------------------------------------------------------------------------
TEMP_ALERT = 75.0           # °C, sustained over two checks
DROP_ALERT = 3              # streams ending by themselves within DROP_WINDOW
DROP_WINDOW = 15 * 60
ALERT_COOLDOWN = 3600       # same alert at most once an hour
_drops = []
_alerted = {}


def ha_notify(key, message):
    """Send a health alert to every configured HA notify target (rate-limited).
    Returns how many targets accepted it."""
    if time.time() - _alerted.get(key, 0) < ALERT_COOLDOWN:
        return 0
    _alerted[key] = time.time()
    base = (CFG.get("ha_url") or "").rstrip("/")
    token = CFG.get("ha_token")
    if not base or not token:
        return 0
    sent = 0
    for target in CFG.get("ha_notify") or []:
        path = ("persistent_notification/create" if target == "persistent_notification"
                else f"notify/{target}")
        req = urllib.request.Request(
            f"{base}/api/services/{path}",
            data=json.dumps({"title": "Kanepe", "message": message}).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method="POST")
        try:
            urllib.request.urlopen(req, timeout=8).read()
            sent += 1
        except Exception:  # noqa: BLE001
            pass
    return sent


def note_stream_drop():
    now = time.time()
    _drops.append(now)
    del _drops[:-DROP_ALERT * 2]
    if len([t for t in _drops if now - t < DROP_WINDOW]) >= DROP_ALERT:
        ha_notify("drops", T("alert_drops", n=DROP_ALERT))


def _health_poller():
    hot = 0
    while True:
        time.sleep(30)
        with _home_lock:
            temp = (_home_data.get("sys") or {}).get("temp")
        hot = hot + 1 if temp and temp >= TEMP_ALERT else 0
        if hot >= 2:
            ha_notify("temp", T("alert_temp", t=temp))
        remote = subprocess.run(["systemctl", "is-active", "--quiet", "tv-kiosk-remote"]).returncode
        if remote != 0:
            ha_notify("remote", T("alert_remote"))


def _restore_mpv_if_needed():
    """On startup, if the last state was a Kick channel via mpv, relaunch it."""
    time.sleep(3)
    st = read_state()
    if st.get("player") == "mpv" and st.get("channel") and not mpv_running():
        start_mpv(st["channel"])


def main():
    threading.Thread(target=_kick_watcher, daemon=True).start()
    threading.Thread(target=_followed_poller, daemon=True).start()
    threading.Thread(target=_weather_poller, daemon=True).start()
    threading.Thread(target=_ha_poller, daemon=True).start()
    threading.Thread(target=_sys_poller, daemon=True).start()
    threading.Thread(target=_printer_poller, daemon=True).start()
    threading.Thread(target=_mpv_watcher, daemon=True).start()
    threading.Thread(target=_streamlink, daemon=True).start()   # warm it before the first stream
    threading.Thread(target=_list_watcher, daemon=True).start()
    threading.Thread(target=_health_poller, daemon=True).start()
    if CFG.get("kick_use_mpv"):
        threading.Thread(target=_restore_mpv_if_needed, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Kanepe controller on :{PORT} (cdp :{CDP_PORT})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
