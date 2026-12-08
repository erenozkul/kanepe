<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
    <img src="docs/logo.png" alt="Kanepe" width="420">
  </picture>
</p>

<p align="center"><em>Un kiosco de streaming pensado para el sofá, para Raspberry Pi.</em></p>

<p align="center"><a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <a href="README.de.md">Deutsch</a> · <b>Español</b> · <a href="README.fr.md">Français</a> · <a href="README.pt-BR.md">Português (Brasil)</a> · <a href="README.ru.md">Русский</a></p>

<p align="center">
  <a href="https://github.com/erenozkul/kanepe/releases/latest"><img src="https://badgen.net/github/tag/erenozkul/kanepe?label=release" alt="Última versión"></a>
  <a href="LICENSE"><img src="https://badgen.net/github/license/erenozkul/kanepe" alt="Licencia: MIT"></a>
</p>

Convierte una Raspberry Pi detrás de tu tele en una pantalla para el salón. Muestra
directos de **Kick** y el panel de tu casa. Lo controlas con el **mando de la propia tele**
(HDMI-CEC) y con un panel web pensado para el móvil.

- **Pantalla de inicio**: qué canales que sigues están en directo (vista previa grande,
  fila de tarjetas, cambio automático), reloj, tiempo, sensores de Home Assistant y
  estado de la Pi. Por la noche, un reloj tenue.
- **Los directos** se reproducen en `mpv` con decodificación por hardware y empiezan en
  unos 3 segundos. Si un directo se corta, se reconecta solo. ◀ ▶ en el mando abre una
  tira de canales sobre el vídeo, OK cambia de canal y BACK vuelve al inicio. ▲ en la tira
  elige la calidad del directo (también en la pestaña del mando del panel). Al empezar un
  directo, una tarjeta te dice quién estás viendo.
- **Notificaciones**: "X went live" (X está en directo) en la tele. Las alertas de estado
  (Pi demasiado caliente, el directo se corta una y otra vez, servicio del mando caído)
  van a los destinos de notificación de Home Assistant que elijas.
- **Perfiles**: cada persona de la casa tiene su propia cuenta de Kick, sus favoritos, sus
  ajustes de la pantalla de inicio y sus notificaciones. Al encender, la tele pregunta
  "Who's watching?" (¿quién está viendo?).
- **Cámara de la impresora** en imagen en imagen mientras una impresora Klipper/Moonraker
  está imprimiendo. Muestra el progreso, el tiempo restante, la capa y las temperaturas.
  También te dice cómo terminó la impresión.
  Cuando una impresión termina, recibes un aviso en la TV y en Home Assistant.
- **Panel web** (se puede instalar como app en el móvil): mando, canales, inicio de sesión
  en Kick, ajustes, Home Assistant, seguridad y registros. Los favoritos, los sensores de
  la pantalla de inicio y los destinos de notificación se eligen de listas, no se
  escriben. Disponible en inglés y turco.

![Pantalla de inicio de la tele: canales que sigues en directo, tiempo, sensores](docs/screenshots/tv-home.jpg)

Pulsa ◀ ▶ mientras ves un directo para abrir la tira de canales sobre la imagen:

![Tira de canales sobre un directo](docs/screenshots/tv-strip.jpg)

El panel web, en el móvil y en el ordenador:

![Panel en un móvil: mando, inicio de sesión en Kick, ajustes de pantalla](docs/screenshots/panel-phone.jpg)

![Panel en un ordenador](docs/screenshots/panel-desktop.jpg)

<sub>Las capturas usan canales inventados.</sub>

## Requisitos

- Raspberry Pi 4/5 con Raspberry Pi OS (Bookworm o más reciente, escritorio / labwc)
- Una tele con HDMI-CEC en cualquier entrada HDMI (para el mando; todo lo demás
  funciona sin ella)
- Una cuenta de Kick (la lista de canales seguidos necesita tu sesión)

## Instalación

```bash
git clone https://github.com/erenozkul/kanepe.git ~/kanepe
cd ~/kanepe && ./install.sh
```

El script instala los paquetes, un venv de Python, los servicios y la sesión kiosco de
labwc. Después activa el inicio de sesión automático del escritorio
(`sudo raspi-config` → System → Auto login), reinicia y abre `http://kanepe.local`
(o la dirección IP de la Pi) en tu móvil.
El instalador llama `kanepe` a una Pi nueva. Si la tuya ya tiene otro nombre, el panel
está en `http://<ese-nombre>.local`. El puerto 80 se redirige al puerto 8080 del panel,
que también sigue funcionando.

Para renombrar una Pi existente a `kanepe` (cambia `oldname` por su nombre actual):

```bash
sudo hostnamectl set-hostname kanepe && sudo sed -i 's/\boldname\b/kanepe/g' /etc/hosts && sudo systemctl restart avahi-daemon
```

## Primer uso

1. **Pon una contraseña al panel.** Mientras no haya una, el panel y la API están abiertos
   a toda tu red. Hazlo lo primero.
2. **Kick → Sign in with Kick** (iniciar sesión con Kick). kick.com se abre en un navegador
   sin interfaz en la Pi y se muestra reflejado en el panel: toca la imagen, escribe en la
   caja de debajo y pulsa Send (enviar). Funciona con 2FA. Cuando Kick te acepta, la sesión
   se guarda en la Pi y el navegador se cierra.
   (La API pública de Kick no tiene un endpoint de "canales seguidos", así que el kiosco
   usa tu sesión web. Nunca sale de la Pi.)
3. Pestañas **Display / Home Assistant / Printer** (pantalla / Home Assistant /
   impresora): idioma, horas de noche, sensores, etc.

### Añadir a la pantalla de inicio

- **iPhone**: Safari → Compartir → *Add to Home Screen* (añadir a pantalla de inicio).
  Funciona con HTTP normal.
- **Android**: Chrome solo instala apps web servidas por HTTPS. Con HTTP usa
  *Add to Home screen* (un acceso directo), o pon el panel detrás de HTTPS (por ejemplo,
  un proxy inverso o Tailscale Serve) para tener la app completa y el modo sin conexión.

## Seguridad

| Quién | Cómo entra |
|-------|------------|
| Navegadores | Contraseña del panel → cookie de sesión de 30 días (HttpOnly, SameSite=Lax) |
| Automatizaciones | Clave de API: `Authorization: Bearer tvk_…` (pestaña Security; se muestra una sola vez) |
| La propia Pi | Se confía en las peticiones desde localhost (páginas de la tele, escucha del mando) |

Las contraseñas se guardan con hash PBKDF2. Los tokens de sesión y la clave de API se
guardan solo como hashes SHA-256 en `auth.json` (modo 600). El inicio de sesión tiene un
límite de intentos por dirección. Las peticiones del navegador a la API deben llevar la
cabecera `X-TVK: 1`, que bloquea las peticiones entre sitios. El panel es para tu red
doméstica: no expongas el puerto 80 ni el 8080 a internet.

## API

Base: `http://kanepe.local` (o `:8080`). Si hay una contraseña, envía la cabecera con la clave de API.
Todos los endpoints aceptan `GET` con parámetros de consulta o `POST` con JSON.

| Acción | Ruta | Parámetros |
|--------|------|-----------|
| Abrir un canal de Kick | `/open_kick` | `channel` |
| Abrir el canal en directo número N | `/open_live` | `i` |
| Abrir cualquier página web | `/open_url` | `url` |
| Pantalla de inicio | `/go_home` | |
| Tecla del mando | `/remote_key` | `key`: up, down, left, right, ok, back, pip |
| Activar o desactivar el PiP de la impresora | `/pip_toggle` | |
| Calidad del directo (POST) | `/api/quality` | `quality`: auto, 1080p60, 720p60, 480p… |
| Cambiar de perfil (POST) | `/api/profile/switch` | `id` |
| Estado | `/status` | |
| Salud (sin autenticación) | `/healthz` | |

```bash
curl -H "Authorization: Bearer $TVK_KEY" "http://kanepe.local/open_kick?channel=somechannel"
```

### Home Assistant

[`ha/configuration.yaml`](ha/configuration.yaml) incluye `rest_command`s, un sensor de
estado y sensores de plantilla. Guarda la clave en `secrets.yaml` como
`kanepe_auth: "Bearer tvk_…"`.

## Cómo funciona

| Capa | Qué | Lo inicia |
|------|-----|-----------|
| Sesión | labwc (Wayland), inicio de sesión automático | Raspberry Pi OS |
| Pantalla de inicio | `kiosk.sh` → Chromium `--kiosk` en `/display`, bucle de reinicio | autostart de labwc |
| Directos | el controlador resuelve la URL HLS (sesión streamlink en caliente) → `play_kick.sh` → mpv (V4L2 H.264) | controlador |
| Tira de canales | segunda ventana de Chromium `/strip`, se muestra u oculta con `wlrctl` | controlador |
| PiP de la impresora | `ffplay` para la webcam + una barra de información en Chromium `/pip` | controlador |
| Controlador | `controller.py`: API HTTP + panel en :8080, CDP hacia Chromium | `systemd --user` |
| Puerto 80 | `tv-kiosk-port80`: redirección de nftables 80 → 8080 | servicio del sistema |
| Mando | `remote_listener.py`: teclas CEC → controlador | servicio del sistema |
| Encendido de la tele | `tv_power_monitor.sh`: CEC standby/on → detiene o inicia el navegador | `systemd --user` |

El último canal o página mostrado se guarda en `state.json` y se restaura después de un
fallo o un reinicio.

## Archivos

| Archivo | Para qué sirve |
|---------|----------------|
| `config.json` | Ajustes y perfiles (se crea a partir de `config.example.json`; el panel lo edita) |
| `profiles/<id>/kick_cookies.json` | La sesión de Kick de ese perfil (la escribe el inicio de sesión) |
| `auth.json` | Hash de la contraseña del panel, sesiones, hash de la clave de API |

## Solución de problemas

```bash
systemctl --user status tv-kiosk-controller      # controller
journalctl --user -u tv-kiosk-controller -f
tail -f ~/kanepe/kiosk.log ~/kanepe/mpv.log   # or System → Logs in the panel
```

¿Los directos tardan en empezar (5 s o más)? Muchas veces es el DNS: la Pi espera
respuestas IPv6 (AAAA) que nunca llegan. El servicio del controlador ya define
`RES_OPTIONS=single-request`. Para arreglarlo en toda la Pi (NetworkManager):

```bash
sudo nmcli connection modify "Wired connection 1" ipv4.dns-options single-request
sudo nmcli connection up "Wired connection 1"
```

¿Olvidaste la contraseña del panel? En la Pi: `rm ~/kanepe/auth.json` y reinicia el
controlador. El panel te pedirá una nueva.

## Licencia

MIT
