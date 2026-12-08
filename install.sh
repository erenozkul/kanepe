#!/usr/bin/env bash
# Kanepe installer for Raspberry Pi OS (Bookworm or newer, labwc desktop).
# Run as the desktop user (not root) from the cloned folder:  ./install.sh
# It asks for sudo once to install packages and the remote-control service.
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ "$(id -u)" -ne 0 ] || { echo "Run as your desktop user, not root."; exit 1; }
cd "$DIR"

echo "==> Packages"
sudo apt-get update
sudo apt-get install -y chromium mpv streamlink ffmpeg v4l-utils wlr-randr wlrctl kanshi \
  wireplumber python3-venv nftables

echo "==> Python venv"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q --upgrade websocket-client streamlink

echo "==> Config"
[ -f config.json ] || cp config.example.json config.json
chmod +x kiosk.sh play_kick.sh tv_power_monitor.sh

echo "==> Services"
mkdir -p ~/.config/systemd/user
for u in tv-kiosk-controller tv-kiosk-power; do
  sed "s|/home/pi/tv-kiosk|$DIR|g" "systemd/$u.service" > ~/.config/systemd/user/$u.service
done
sed "s|/home/pi/tv-kiosk|$DIR|g" systemd/tv-kiosk-remote.service | sudo tee /etc/systemd/system/tv-kiosk-remote.service >/dev/null
sudo loginctl enable-linger "$USER"       # user services run without a login
systemctl --user daemon-reload
systemctl --user enable --now tv-kiosk-controller tv-kiosk-power
sudo systemctl daemon-reload
sudo systemctl enable --now tv-kiosk-remote
# a fresh Pi is "raspberrypi"; call it kanepe so the panel is http://kanepe.local
if [ "$(hostname)" = raspberrypi ]; then
  sudo hostnamectl set-hostname kanepe
  sudo sed -i 's/\braspberrypi\b/kanepe/g' /etc/hosts
  sudo systemctl restart avahi-daemon || true
fi
# panel on plain http://<pi>/ too: port 80 -> 8080 (the controller runs unprivileged)
sudo cp systemd/tv-kiosk-port80.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable tv-kiosk-port80
sudo systemctl restart tv-kiosk-port80

echo "==> Wayland session (labwc)"
mkdir -p ~/.config/labwc ~/.config/kanshi
backup() { [ -f "$1" ] && [ ! -f "$1.orig" ] && cp "$1" "$1.orig" || true; }
backup ~/.config/labwc/autostart; backup ~/.config/labwc/rc.xml; backup ~/.config/labwc/environment
sed "s|/home/pi/tv-kiosk|$DIR|g" config/labwc-autostart > ~/.config/labwc/autostart
cp config/labwc-rc.xml ~/.config/labwc/rc.xml
cp config/labwc-environment ~/.config/labwc/environment
[ -f ~/.config/kanshi/config ] || cp config/kanshi.config ~/.config/kanshi/config

IP=$(hostname -I | awk '{print $1}'); HOST=$(hostname)
cat <<EOF

Done. Next:
  1. Enable desktop autologin:  sudo raspi-config  → System → Boot / Auto login → Desktop Autologin
  2. Reboot:                    sudo reboot
  3. Open the panel:            http://$HOST.local  or  http://$IP   (set a password first, then sign in to Kick)

Original labwc files were kept as *.orig in ~/.config/labwc.
EOF
