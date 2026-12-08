<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
    <img src="docs/logo.png" alt="Kanepe" width="420">
  </picture>
</p>

<p align="center"><em>Ein Stream-Kiosk für Raspberry Pi, gemacht fürs Sofa.</em></p>

<p align="center"><a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <b>Deutsch</b> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.pt-BR.md">Português (Brasil)</a> · <a href="README.ru.md">Русский</a></p>

<p align="center">
  <a href="https://github.com/erenozkul/kanepe/releases/latest"><img src="https://badgen.net/github/tag/erenozkul/kanepe?label=release" alt="Neueste Version"></a>
  <a href="LICENSE"><img src="https://badgen.net/github/license/erenozkul/kanepe" alt="Lizenz: MIT"></a>
</p>

Mach aus einem Raspberry Pi hinter deinem Fernseher einen Wohnzimmer-Bildschirm für **Kick**-Livestreams
und dein Smart-Home-Dashboard. Du steuerst ihn mit der **Fernbedienung deines Fernsehers** (HDMI-CEC) und einem
handyfreundlichen Web-Panel.

- **Startbildschirm**: Wer von deinen Followern live ist (große Vorschau, Kartenreihe, automatisches Weiterschalten), Uhr,
  Wetter, Home-Assistant-Sensoren, Pi-Zustand. Nachts gibt es eine gedimmte Uhr.
- **Streams** laufen in `mpv` mit Hardware-Decoding und starten in etwa 3 Sekunden.
  Ein abgebrochener Stream verbindet sich von selbst neu. ◀ ▶ auf der Fernbedienung öffnet eine Kanalleiste
  über dem Video, OK wechselt den Kanal, BACK geht zurück zum Startbildschirm. ▲ auf der Leiste wählt die Stream-Qualität
  (geht auch im Remote-Tab des Panels). Eine "Läuft gerade"-Karte zeigt beim Start eines Streams, wen du
  gerade schaust.
- **Benachrichtigungen**: "X ist live gegangen" auf dem Fernseher. Zustandswarnungen (Pi zu heiß, Stream bricht
  ständig ab, Fernbedienungs-Dienst ausgefallen) gehen an die Home-Assistant-Notify-Ziele, die du auswählst.
- **Profile**: Jeder im Haushalt bekommt sein eigenes Kick-Konto, eigene Favoriten, Einstellungen für den
  Startbildschirm und Benachrichtigungen. Der Fernseher fragt beim Einschalten "Who's watching?" (Wer schaut?).
- **Drucker-Kamera** als Bild-in-Bild, solange ein Klipper/Moonraker-Drucker druckt,
  mit Fortschritt, Restzeit, Schicht und Temperaturen. Am Ende zeigt sie, wie der Druck ausgegangen ist.
  Ist ein Druck fertig, bekommst du eine Meldung auf dem TV und in Home Assistant.
- **Web-Panel** (auf dem Handy als App installierbar): Fernbedienung, Kanäle, Kick-Anmeldung,
  Einstellungen, Home Assistant, Sicherheit, Logs. Favoriten, Sensoren für den Startbildschirm und Notify-Ziele
  wählst du aus Listen aus, du musst nichts tippen. Englisch und Türkisch.

![TV-Startbildschirm: wer von deinen Followern live ist, Wetter, Sensoren](docs/screenshots/tv-home.jpg)

Drück ◀ ▶ während du schaust, dann erscheint die Kanalleiste über dem Stream:

![Kanalleiste über einem Stream](docs/screenshots/tv-strip.jpg)

Das Web-Panel auf einem Handy und auf einem Computer:

![Panel auf dem Handy: Fernbedienung, Kick-Anmeldung, Anzeigeeinstellungen](docs/screenshots/panel-phone.jpg)

![Panel auf dem Computer](docs/screenshots/panel-desktop.jpg)

<sub>Die Screenshots zeigen erfundene Kanäle.</sub>

## Voraussetzungen

- Raspberry Pi 4/5 mit Raspberry Pi OS (Bookworm oder neuer, Desktop / labwc)
- Ein Fernseher mit HDMI-CEC an einem beliebigen HDMI-Eingang (für die Fernbedienung; alles andere geht
  auch ohne)
- Ein Kick-Konto (die Liste der gefolgten Kanäle braucht deine Sitzung)

## Installation

```bash
git clone https://github.com/erenozkul/kanepe.git ~/kanepe
cd ~/kanepe && ./install.sh
```

Das Skript installiert die Pakete, eine Python-venv, die Dienste und die labwc-Kiosk-Sitzung.
Aktiviere danach die automatische Desktop-Anmeldung (`sudo raspi-config` → System → Auto login),
starte neu und öffne `http://kanepe.local` (oder die IP-Adresse des Pi) auf deinem Handy.
Der Installer nennt einen frischen Pi `kanepe`. Hat deiner schon einen anderen Namen, erreichst du das
Panel unter `http://<that-name>.local`. Port 80 wird auf den eigenen Port 8080 des Panels weitergeleitet.
Der funktioniert weiterhin auch direkt.

So benennst du einen vorhandenen Pi in `kanepe` um (ersetze `oldname` durch seinen aktuellen Namen):

```bash
sudo hostnamectl set-hostname kanepe && sudo sed -i 's/\boldname\b/kanepe/g' /etc/hosts && sudo systemctl restart avahi-daemon
```

## Erster Start

1. **Lege ein Panel-Passwort fest.** Solange keins gesetzt ist, sind Panel und API für dein
   ganzes Netzwerk offen. Mach das also zuerst.
2. **Kick → Sign in with Kick** (Mit Kick anmelden). kick.com öffnet sich in einem Headless-Browser auf dem Pi und wird
   ins Panel gespiegelt: Tipp auf das Bild, tippe in das Feld darunter, drück Send (Senden).
   2FA funktioniert. Sobald Kick dich akzeptiert, wird die Sitzung auf dem Pi gespeichert und der Browser schließt sich.
   (Die öffentliche Kick-API hat keinen Endpunkt für "gefolgte Kanäle", deshalb nutzt der Kiosk deine
   Website-Sitzung. Sie verlässt den Pi nie.)
3. Tabs **Display / Home Assistant / Printer** (Anzeige / Home Assistant / Drucker): Sprache, Nachtzeiten, Sensoren usw.

### Zum Home-Bildschirm hinzufügen

- **iPhone**: Safari → Share → *Add to Home Screen* (Teilen → Zum Home-Bildschirm). Geht auch über einfaches HTTP.
- **Android**: Chrome installiert Web-Apps nur über HTTPS. Über HTTP nimm
  *Add to Home screen* (eine Verknüpfung), oder stell das Panel hinter HTTPS (z. B. einen Reverse
  Proxy oder Tailscale Serve), um die volle App und die Offline-Hülle zu bekommen.

## Sicherheit

| Wer | Wie er hineinkommt |
|-----|--------------------|
| Browser | Panel-Passwort → 30-Tage-Sitzungs-Cookie (HttpOnly, SameSite=Lax) |
| Automatisierungen | API-Key: `Authorization: Bearer tvk_…` (Tab "Security" (Sicherheit); wird nur einmal angezeigt) |
| Der Pi selbst | Anfragen von localhost sind vertrauenswürdig (TV-Seiten, Fernbedienungs-Listener) |

Passwörter werden mit PBKDF2 gehasht. Sitzungs-Tokens und der API-Key werden nur als
SHA-256-Hashes in `auth.json` gespeichert (Modus 600). Die Anmeldung ist pro Adresse ratenbegrenzt.
Browser-Anfragen an die API müssen einen `X-TVK: 1`-Header mitschicken, das blockiert
seitenübergreifende Anfragen. Das Panel ist für dein Heimnetz gedacht. Gib Port 80 oder 8080
nicht ins Internet frei.

## API

Basis: `http://kanepe.local` (oder `:8080`). Wenn ein Passwort gesetzt ist, schick den API-Key-Header mit.
Jeder Endpunkt akzeptiert `GET` mit Query-Parametern oder `POST` mit JSON.

| Aktion | Pfad | Parameter |
|--------|------|-----------|
| Einen Kick-Kanal öffnen | `/open_kick` | `channel` |
| Den N-ten Live-Kanal öffnen | `/open_live` | `i` |
| Eine beliebige Webseite öffnen | `/open_url` | `url` |
| Startbildschirm | `/go_home` | |
| Fernbedienungstaste | `/remote_key` | `key`: up, down, left, right, ok, back, pip |
| Drucker-PiP umschalten | `/pip_toggle` | |
| Stream-Qualität (POST) | `/api/quality` | `quality`: auto, 1080p60, 720p60, 480p… |
| Profil wechseln (POST) | `/api/profile/switch` | `id` |
| Status | `/status` | |
| Zustand (ohne Auth) | `/healthz` | |

```bash
curl -H "Authorization: Bearer $TVK_KEY" "http://kanepe.local/open_kick?channel=somechannel"
```

### Home Assistant

[`ha/configuration.yaml`](ha/configuration.yaml) enthält `rest_command`s, einen Status-Sensor und
Template-Sensoren. Trag den Key in `secrets.yaml` ein als
`kanepe_auth: "Bearer tvk_…"`.

## So funktioniert's

| Schicht | Was | Gestartet von |
|---------|-----|---------------|
| Sitzung | labwc (Wayland), Autologin | Raspberry Pi OS |
| Startbildschirm | `kiosk.sh` → Chromium `--kiosk` auf `/display`, Neustart-Schleife | labwc-Autostart |
| Streams | Controller löst die HLS-URL auf (warme streamlink-Sitzung) → `play_kick.sh` → mpv (V4L2 H.264) | Controller |
| Kanalleiste | zweites Chromium-Fenster `/strip`, mit `wlrctl` ein- und ausgeblendet | Controller |
| Drucker-PiP | `ffplay` für die Webcam + eine Chromium-Infoleiste `/pip` | Controller |
| Controller | `controller.py`: HTTP-API + Panel auf :8080, CDP zu Chromium | `systemd --user` |
| Port 80 | `tv-kiosk-port80`: nftables-Umleitung 80 → 8080 | System-Dienst |
| Fernbedienung | `remote_listener.py`: CEC-Tasten → Controller | System-Dienst |
| TV-Strom | `tv_power_monitor.sh`: CEC Standby/An → Browser stoppen/starten | `systemd --user` |

Der zuletzt gezeigte Kanal bzw. die letzte Seite wird in `state.json` gespeichert und nach einem Absturz oder Neustart wiederhergestellt.

## Dateien

| Datei | Zweck |
|-------|-------|
| `config.json` | Einstellungen und Profile (wird aus `config.example.json` erzeugt; das Panel bearbeitet sie) |
| `profiles/<id>/kick_cookies.json` | Die Kick-Sitzung dieses Profils (wird bei der Anmeldung geschrieben) |
| `auth.json` | Hash des Panel-Passworts, Sitzungen, Hash des API-Keys |

## Fehlersuche

```bash
systemctl --user status tv-kiosk-controller      # controller
journalctl --user -u tv-kiosk-controller -f
tail -f ~/kanepe/kiosk.log ~/kanepe/mpv.log   # or System → Logs in the panel
```

Streams starten langsam (5 s oder mehr)? Oft liegt es am DNS: Der Pi wartet auf IPv6-(AAAA-)
Antworten, die nie kommen. Der Controller-Dienst setzt schon
`RES_OPTIONS=single-request`. So behebst du es für den ganzen Pi (NetworkManager):

```bash
sudo nmcli connection modify "Wired connection 1" ipv4.dns-options single-request
sudo nmcli connection up "Wired connection 1"
```

Panel-Passwort vergessen? Auf dem Pi: `rm ~/kanepe/auth.json` und den
Controller neu starten. Das Panel fragt dann nach einem neuen Passwort.

## Lizenz

MIT
