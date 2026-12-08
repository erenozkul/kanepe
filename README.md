<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
    <img src="docs/logo.png" alt="Kanepe" width="420">
  </picture>
</p>

<p align="center"><em>A couch-first stream kiosk for Raspberry Pi.</em></p>

<p align="center"><b>English</b> · <a href="README.tr.md">Türkçe</a> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.pt-BR.md">Português (Brasil)</a> · <a href="README.ru.md">Русский</a></p>

<p align="center">
  <a href="https://github.com/erenozkul/kanepe/releases/latest"><img src="https://badgen.net/github/tag/erenozkul/kanepe?label=release" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://badgen.net/github/license/erenozkul/kanepe" alt="License: MIT"></a>
</p>

Turn a Raspberry Pi behind your TV into a living-room screen for **Kick** live streams
and your home dashboard, driven by the **TV's own remote** (HDMI-CEC) and a phone-friendly
web panel.

- **Home screen**: who you follow is live (big preview, card row, auto-slide), clock,
  weather, Home Assistant sensors, Pi health. A dim clock at night.
- **Streams** play in `mpv` with hardware decoding and start in about 3 seconds;
  a dropped stream reconnects by itself. ◀ ▶ on the remote opens a channel strip
  over the video, OK switches, BACK returns home. ▲ on the strip picks the stream
  quality (also on the panel's remote tab); a now-playing card shows who you're
  watching when a stream starts.
- **Notifications**: "X went live" on the TV; health alerts (Pi too hot, stream keeps
  dropping, remote service down) to the Home Assistant notify targets you pick.
- **Profiles**: everyone in the house gets their own Kick account, favourites, home
  screen settings and notifications. The TV asks "Who's watching?" when it turns on.
- **Printer camera** picture-in-picture while a Klipper/Moonraker printer is printing,
  with progress, time left, layer and temperatures; shows how the print ended.
  When a print ends you get an alert on the TV and in Home Assistant.
- **Web panel** (installable as an app on your phone): remote, channels, Kick sign-in,
  settings, Home Assistant, security, logs. Favourites, home screen sensors and notify
  targets are picked from lists, not typed. English and Turkish.

![TV home screen: who you follow is live, weather, sensors](docs/screenshots/tv-home.jpg)

Press ◀ ▶ while watching to bring up the channel strip over the stream:

![Channel strip over a stream](docs/screenshots/tv-strip.jpg)

The web panel, on a phone and on a computer:

![Panel on a phone: remote, Kick sign-in, display settings](docs/screenshots/panel-phone.jpg)

![Panel on a computer](docs/screenshots/panel-desktop.jpg)

<sub>Screenshots use made-up channels.</sub>

## Requirements

- Raspberry Pi 4/5 with Raspberry Pi OS (Bookworm or newer, desktop / labwc)
- A TV with HDMI-CEC on any HDMI input (for the remote; everything else works
  without it)
- A Kick account (the followed-channels list needs your session)

## Install

```bash
git clone https://github.com/erenozkul/kanepe.git ~/kanepe
cd ~/kanepe && ./install.sh
```

The script installs the packages, a Python venv, the services and the labwc kiosk
session. Then enable desktop autologin (`sudo raspi-config` → System → Auto login),
reboot, and open `http://kanepe.local` (or the Pi's IP address) on your phone.
The installer names a fresh Pi `kanepe`; if yours already has another name, the
panel is at `http://<that-name>.local`. Port 80 is forwarded to the panel's own
port 8080, which also still works.

To rename an existing Pi to `kanepe` (replace `oldname` with its current name):

```bash
sudo hostnamectl set-hostname kanepe && sudo sed -i 's/\boldname\b/kanepe/g' /etc/hosts && sudo systemctl restart avahi-daemon
```

## First run

1. **Set a panel password.** Until one is set the panel and API are open to your
   whole network, so do this first.
2. **Kick → Sign in with Kick.** kick.com opens in a headless browser on the Pi and is
   mirrored into the panel: tap the picture, type into the box under it, press Send.
   2FA works. Once Kick accepts you the session is saved on the Pi and the browser closes.
   (Kick's public API has no "followed channels" endpoint, so the kiosk uses your
   website session. It never leaves the Pi.)
3. **Display / Home Assistant / Printer** tabs: language, night hours, sensors, etc.

### Add to home screen

- **iPhone**: Safari → Share → *Add to Home Screen*. Works over plain HTTP.
- **Android**: Chrome only installs web apps served over HTTPS. Over HTTP use
  *Add to Home screen* (a shortcut), or put the panel behind HTTPS (e.g. a reverse
  proxy or Tailscale Serve) to get the full app and offline shell.

## Security

| Who | How it gets in |
|-----|----------------|
| Browsers | Panel password → 30-day session cookie (HttpOnly, SameSite=Lax) |
| Automations | API key: `Authorization: Bearer tvk_…` (Security tab; shown once) |
| The Pi itself | Requests from localhost are trusted (TV pages, remote listener) |

Passwords are PBKDF2-hashed; session tokens and the API key are stored only as
SHA-256 hashes in `auth.json` (mode 600). Sign-in is rate-limited per address.
Browser requests to the API must carry an `X-TVK: 1` header, which blocks
cross-site requests. The panel is meant for your home network; do not expose
port 80 or 8080 to the internet.

## API

Base: `http://kanepe.local` (or `:8080`). With a password set, send the API key header.
Every endpoint accepts `GET` with query parameters or `POST` with JSON.

| Action | Path | Parameters |
|--------|------|-----------|
| Open a Kick channel | `/open_kick` | `channel` |
| Open the Nth live channel | `/open_live` | `i` |
| Open any web page | `/open_url` | `url` |
| Home screen | `/go_home` | |
| Remote key | `/remote_key` | `key`: up, down, left, right, ok, back, pip |
| Toggle printer PiP | `/pip_toggle` | |
| Stream quality (POST) | `/api/quality` | `quality`: auto, 1080p60, 720p60, 480p… |
| Switch profile (POST) | `/api/profile/switch` | `id` |
| Status | `/status` | |
| Health (no auth) | `/healthz` | |

```bash
curl -H "Authorization: Bearer $TVK_KEY" "http://kanepe.local/open_kick?channel=somechannel"
```

### Home Assistant

[`ha/configuration.yaml`](ha/configuration.yaml) has `rest_command`s, a status sensor and
template sensors. Put the key in `secrets.yaml` as
`kanepe_auth: "Bearer tvk_…"`.

## How it works

| Layer | What | Started by |
|-------|------|-----------|
| Session | labwc (Wayland), autologin | Raspberry Pi OS |
| Home screen | `kiosk.sh` → Chromium `--kiosk` on `/display`, restart loop | labwc autostart |
| Streams | controller resolves the HLS URL (warm streamlink session) → `play_kick.sh` → mpv (V4L2 H.264) | controller |
| Channel strip | second Chromium window `/strip`, shown/hidden with `wlrctl` | controller |
| Printer PiP | `ffplay` for the webcam + a Chromium info bar `/pip` | controller |
| Controller | `controller.py`: HTTP API + panel on :8080, CDP to Chromium | `systemd --user` |
| Port 80 | `tv-kiosk-port80`: nftables redirect 80 → 8080 | system service |
| Remote | `remote_listener.py`: CEC keys → controller | system service |
| TV power | `tv_power_monitor.sh`: CEC standby/on → stop/start browser | `systemd --user` |

The last shown channel/page is kept in `state.json` and restored after a crash or reboot.

## Files

| File | Purpose |
|------|---------|
| `config.json` | Settings and profiles (created from `config.example.json`; the panel edits it) |
| `profiles/<id>/kick_cookies.json` | That profile's Kick session (written by the sign-in) |
| `auth.json` | Panel password hash, sessions, API key hash |

## Troubleshooting

```bash
systemctl --user status tv-kiosk-controller      # controller
journalctl --user -u tv-kiosk-controller -f
tail -f ~/kanepe/kiosk.log ~/kanepe/mpv.log   # or System → Logs in the panel
```

Streams slow to start (5 s or more)? Often DNS: the Pi waits for IPv6 (AAAA)
answers that never come. The controller service already sets
`RES_OPTIONS=single-request`; to fix it for the whole Pi (NetworkManager):

```bash
sudo nmcli connection modify "Wired connection 1" ipv4.dns-options single-request
sudo nmcli connection up "Wired connection 1"
```

Forgot the panel password? On the Pi: `rm ~/kanepe/auth.json` and restart the
controller; the panel asks for a new one.

## License

MIT
