<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
    <img src="docs/logo.png" alt="Kanepe" width="420">
  </picture>
</p>

<p align="center"><em>Um kiosk de streams pensado para o sofá, para Raspberry Pi.</em></p>

<p align="center"><a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <b>Português (Brasil)</b> · <a href="README.ru.md">Русский</a></p>

<p align="center">
  <a href="https://github.com/erenozkul/kanepe/releases/latest"><img src="https://badgen.net/github/tag/erenozkul/kanepe?label=release" alt="Última versão"></a>
  <a href="LICENSE"><img src="https://badgen.net/github/license/erenozkul/kanepe" alt="Licença: MIT"></a>
</p>

Transforme um Raspberry Pi atrás da sua TV em uma tela de sala para transmissões ao vivo da **Kick**
e para o painel da sua casa. Você controla tudo com o **controle remoto da própria TV** (HDMI-CEC) e
um painel web que funciona bem no celular.

- **Tela inicial**: quem você segue está ao vivo (prévia grande, fileira de cards, troca automática), relógio,
  clima, sensores do Home Assistant, saúde do Pi. À noite, só um relógio com pouca luz.
- **Streams** rodam no `mpv` com decodificação por hardware e começam em cerca de 3 segundos.
  Se um stream cair, ele reconecta sozinho. ◀ ▶ no controle abre uma faixa de canais
  sobre o vídeo, OK troca de canal e BACK volta para o início. ▲ na faixa escolhe a qualidade
  do stream (também na aba de controle remoto do painel). Um card de "reproduzindo agora" mostra quem você está
  assistindo quando o stream começa.
- **Notificações**: "X entrou ao vivo" na TV. Alertas de saúde (Pi quente demais, stream caindo toda hora,
  serviço do controle fora do ar) vão para os destinos de notificação do Home Assistant que você escolher.
- **Perfis**: cada pessoa da casa tem a própria conta da Kick, favoritos, ajustes da tela
  inicial e notificações. A TV pergunta "Who's watching?" (quem está assistindo?) quando liga.
- **Câmera da impressora** em picture-in-picture enquanto uma impressora Klipper/Moonraker está imprimindo,
  com progresso, tempo restante, camada e temperaturas. Mostra também como a impressão terminou.
  Quando uma impressão termina, você recebe um aviso na TV e no Home Assistant.
- **Painel web** (instalável como app no celular): controle remoto, canais, login na Kick,
  configurações, Home Assistant, segurança, logs. Favoritos, sensores da tela inicial e destinos de
  notificação são escolhidos em listas, sem digitar. Em inglês e turco.

![Tela inicial da TV: quem você segue está ao vivo, clima, sensores](docs/screenshots/tv-home.jpg)

Aperte ◀ ▶ durante o stream para abrir a faixa de canais sobre a transmissão:

![Faixa de canais sobre um stream](docs/screenshots/tv-strip.jpg)

O painel web, no celular e no computador:

![Painel no celular: controle remoto, login na Kick, ajustes de tela](docs/screenshots/panel-phone.jpg)

![Painel no computador](docs/screenshots/panel-desktop.jpg)

<sub>As capturas de tela usam canais inventados.</sub>

## Requisitos

- Raspberry Pi 4/5 com Raspberry Pi OS (Bookworm ou mais novo, desktop / labwc)
- Uma TV com HDMI-CEC em qualquer entrada HDMI (para o controle remoto; o resto funciona
  sem isso)
- Uma conta da Kick (a lista de canais seguidos precisa da sua sessão)

## Instalação

```bash
git clone https://github.com/erenozkul/kanepe.git ~/kanepe
cd ~/kanepe && ./install.sh
```

O script instala os pacotes, um venv do Python, os serviços e a sessão kiosk do labwc.
Depois, ative o login automático do desktop (`sudo raspi-config` → System → Auto login),
reinicie e abra `http://kanepe.local` (ou o endereço IP do Pi) no celular.
O instalador dá o nome `kanepe` a um Pi novo. Se o seu já tem outro nome, o
painel fica em `http://<esse-nome>.local`. A porta 80 é redirecionada para a porta
própria do painel, a 8080, que continua funcionando também.

Para renomear um Pi existente para `kanepe` (troque `oldname` pelo nome atual):

```bash
sudo hostnamectl set-hostname kanepe && sudo sed -i 's/\boldname\b/kanepe/g' /etc/hosts && sudo systemctl restart avahi-daemon
```

## Primeiro uso

1. **Defina uma senha para o painel.** Enquanto não houver senha, o painel e a API ficam abertos para
   toda a sua rede. Por isso, faça isso primeiro.
2. **Kick → Sign in with Kick** (entrar com a Kick). O kick.com abre em um navegador headless no Pi e é
   espelhado no painel: toque na imagem, digite na caixa abaixo dela e aperte Send (enviar).
   A verificação em duas etapas (2FA) funciona. Quando a Kick aceita você, a sessão é salva no Pi e o navegador fecha.
   (A API pública da Kick não tem um endpoint de "canais seguidos", então o kiosk usa a sessão
   do seu site. Ela nunca sai do Pi.)
3. Abas **Display / Home Assistant / Printer**: idioma, horário noturno, sensores etc.

### Adicionar à tela inicial

- **iPhone**: Safari → Share → *Add to Home Screen* (compartilhar → adicionar à tela de início). Funciona em HTTP simples.
- **Android**: o Chrome só instala web apps servidos por HTTPS. Em HTTP, use
  *Add to Home screen* (um atalho), ou coloque o painel atrás de HTTPS (por exemplo, um proxy
  reverso ou o Tailscale Serve) para ter o app completo e o shell offline.

## Segurança

| Quem | Como entra |
|-----|----------------|
| Navegadores | Senha do painel → cookie de sessão de 30 dias (HttpOnly, SameSite=Lax) |
| Automações | Chave de API: `Authorization: Bearer tvk_…` (aba Security; mostrada uma única vez) |
| O próprio Pi | Requisições do localhost são confiáveis (páginas da TV, listener do controle) |

As senhas usam hash PBKDF2. Os tokens de sessão e a chave de API ficam guardados apenas como
hashes SHA-256 em `auth.json` (modo 600). O login tem limite de tentativas por endereço.
Requisições do navegador para a API precisam levar o cabeçalho `X-TVK: 1`, que bloqueia
requisições entre sites. O painel é feito para a sua rede doméstica. Não exponha
a porta 80 nem a 8080 para a internet.

## API

Base: `http://kanepe.local` (ou `:8080`). Com senha definida, envie o cabeçalho da chave de API.
Todo endpoint aceita `GET` com parâmetros de consulta ou `POST` com JSON.

| Ação | Caminho | Parâmetros |
|--------|------|-----------|
| Abrir um canal da Kick | `/open_kick` | `channel` |
| Abrir o N-ésimo canal ao vivo | `/open_live` | `i` |
| Abrir qualquer página web | `/open_url` | `url` |
| Tela inicial | `/go_home` | |
| Tecla do controle | `/remote_key` | `key`: up, down, left, right, ok, back, pip |
| Alternar PiP da impressora | `/pip_toggle` | |
| Qualidade do stream (POST) | `/api/quality` | `quality`: auto, 1080p60, 720p60, 480p… |
| Trocar de perfil (POST) | `/api/profile/switch` | `id` |
| Status | `/status` | |
| Saúde (sem autenticação) | `/healthz` | |

```bash
curl -H "Authorization: Bearer $TVK_KEY" "http://kanepe.local/open_kick?channel=somechannel"
```

### Home Assistant

O arquivo [`ha/configuration.yaml`](ha/configuration.yaml) traz `rest_command`s, um sensor de status e
sensores de template. Coloque a chave no `secrets.yaml` assim:
`kanepe_auth: "Bearer tvk_…"`.

## Como funciona

| Camada | O quê | Iniciado por |
|-------|------|-----------|
| Sessão | labwc (Wayland), login automático | Raspberry Pi OS |
| Tela inicial | `kiosk.sh` → Chromium `--kiosk` em `/display`, com loop de reinício | autostart do labwc |
| Streams | o controller resolve a URL HLS (sessão streamlink aquecida) → `play_kick.sh` → mpv (V4L2 H.264) | controller |
| Faixa de canais | segunda janela do Chromium em `/strip`, mostrada/escondida com `wlrctl` | controller |
| PiP da impressora | `ffplay` para a webcam + uma barra de informações do Chromium em `/pip` | controller |
| Controller | `controller.py`: API HTTP + painel na :8080, CDP para o Chromium | `systemd --user` |
| Porta 80 | `tv-kiosk-port80`: redirecionamento nftables 80 → 8080 | serviço do sistema |
| Controle remoto | `remote_listener.py`: teclas CEC → controller | serviço do sistema |
| Energia da TV | `tv_power_monitor.sh`: CEC standby/on → para/inicia o navegador | `systemd --user` |

O último canal ou página exibido fica guardado em `state.json` e é restaurado depois de uma queda ou reinício.

## Arquivos

| Arquivo | Para que serve |
|------|---------|
| `config.json` | Configurações e perfis (criado a partir de `config.example.json`; o painel o edita) |
| `profiles/<id>/kick_cookies.json` | A sessão da Kick desse perfil (gravada pelo login) |
| `auth.json` | Hash da senha do painel, sessões, hash da chave de API |

## Solução de problemas

```bash
systemctl --user status tv-kiosk-controller      # controller
journalctl --user -u tv-kiosk-controller -f
tail -f ~/kanepe/kiosk.log ~/kanepe/mpv.log   # or System → Logs in the panel
```

Os streams demoram para começar (5 s ou mais)? Muitas vezes é o DNS: o Pi espera respostas
IPv6 (AAAA) que nunca chegam. O serviço do controller já define
`RES_OPTIONS=single-request`. Para corrigir no Pi inteiro (NetworkManager):

```bash
sudo nmcli connection modify "Wired connection 1" ipv4.dns-options single-request
sudo nmcli connection up "Wired connection 1"
```

Esqueceu a senha do painel? No Pi: `rm ~/kanepe/auth.json` e reinicie o
controller. O painel vai pedir uma senha nova.

## Licença

MIT
