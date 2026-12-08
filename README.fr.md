<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
    <img src="docs/logo.png" alt="Kanepe" width="420">
  </picture>
</p>

<p align="center"><em>Un kiosque de streaming pensé pour le canapé, sur Raspberry Pi.</em></p>

<p align="center"><a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a> · <b>Français</b> · <a href="README.pt-BR.md">Português (Brasil)</a> · <a href="README.ru.md">Русский</a></p>

<p align="center">
  <a href="https://github.com/erenozkul/kanepe/releases/latest"><img src="https://badgen.net/github/tag/erenozkul/kanepe?label=release" alt="Dernière version"></a>
  <a href="LICENSE"><img src="https://badgen.net/github/license/erenozkul/kanepe" alt="Licence : MIT"></a>
</p>

Transforme un Raspberry Pi branché derrière ta télé en écran de salon pour les lives **Kick**
et ton tableau de bord maison. Tu le pilotes avec **la télécommande de ta télé** (HDMI-CEC) et un
panneau web pensé pour le téléphone.

- **Écran d'accueil** : qui tu suis est en live (grand aperçu, rangée de cartes, défilement
  automatique), horloge, météo, capteurs Home Assistant, santé du Pi. Une horloge tamisée la nuit.
- **Les streams** se lancent dans `mpv` avec décodage matériel et démarrent en 3 secondes environ ;
  un stream coupé se reconnecte tout seul. ◀ ▶ sur la télécommande ouvre une bande de chaînes
  par-dessus la vidéo, OK change de chaîne, BACK revient à l'accueil. ▲ sur la bande choisit la
  qualité du stream (aussi dans l'onglet télécommande du panneau) ; une carte « en cours de lecture »
  te dit qui tu regardes quand un stream démarre.
- **Notifications** : « X est en live » sur la télé ; alertes de santé (Pi trop chaud, stream qui
  coupe sans arrêt, service de télécommande arrêté) envoyées aux cibles de notification Home Assistant
  que tu choisis.
- **Profils** : chacun dans la maison a son propre compte Kick, ses favoris, ses réglages d'écran
  d'accueil et ses notifications. La télé demande « Who's watching? » (qui regarde ?) à son allumage.
- **Caméra de l'imprimante** en incrustation (PiP) pendant qu'une imprimante Klipper/Moonraker imprime,
  avec la progression, le temps restant, la couche et les températures ; elle montre aussi comment
  l'impression s'est terminée.
  À la fin d'une impression, tu reçois une alerte sur la TV et dans Home Assistant.
- **Panneau web** (installable comme une appli sur ton téléphone) : télécommande, chaînes, connexion
  à Kick, réglages, Home Assistant, sécurité, journaux. Les favoris, les capteurs de l'écran d'accueil
  et les cibles de notification se choisissent dans des listes, sans rien taper. Disponible en anglais
  et en turc.

![Écran d'accueil de la télé : qui tu suis est en live, météo, capteurs](docs/screenshots/tv-home.jpg)

Appuie sur ◀ ▶ pendant un stream pour afficher la bande de chaînes par-dessus :

![Bande de chaînes par-dessus un stream](docs/screenshots/tv-strip.jpg)

Le panneau web, sur un téléphone et sur un ordinateur :

![Panneau sur un téléphone : télécommande, connexion à Kick, réglages d'affichage](docs/screenshots/panel-phone.jpg)

![Panneau sur un ordinateur](docs/screenshots/panel-desktop.jpg)

<sub>Les captures d'écran utilisent des chaînes inventées.</sub>

## Prérequis

- Raspberry Pi 4/5 avec Raspberry Pi OS (Bookworm ou plus récent, bureau / labwc)
- Une télé avec HDMI-CEC sur n'importe quelle entrée HDMI (pour la télécommande ; tout le reste
  marche sans)
- Un compte Kick (la liste des chaînes suivies a besoin de ta session)

## Installation

```bash
git clone https://github.com/erenozkul/kanepe.git ~/kanepe
cd ~/kanepe && ./install.sh
```

Le script installe les paquets, un venv Python, les services et la session kiosque labwc.
Ensuite, active la connexion automatique au bureau (`sudo raspi-config` → System → Auto login),
redémarre, et ouvre `http://kanepe.local` (ou l'adresse IP du Pi) sur ton téléphone.
L'installeur nomme un Pi neuf `kanepe` ; si le tien a déjà un autre nom, le panneau est
sur `http://<that-name>.local`. Le port 80 est redirigé vers le port 8080 du panneau,
qui fonctionne toujours aussi.

Pour renommer un Pi existant en `kanepe` (remplace `oldname` par son nom actuel) :

```bash
sudo hostnamectl set-hostname kanepe && sudo sed -i 's/\boldname\b/kanepe/g' /etc/hosts && sudo systemctl restart avahi-daemon
```

## Premier lancement

1. **Définis un mot de passe pour le panneau.** Tant qu'il n'y en a pas, le panneau et l'API sont
   ouverts à tout ton réseau. Fais donc ça en premier.
2. **Kick → Sign in with Kick** (se connecter avec Kick). kick.com s'ouvre dans un navigateur sans
   écran sur le Pi et s'affiche en miroir dans le panneau : touche l'image, tape dans la zone
   en dessous, appuie sur Send (envoyer). La 2FA fonctionne. Dès que Kick t'accepte, la session est
   enregistrée sur le Pi et le navigateur se ferme.
   (L'API publique de Kick n'a pas de point d'accès pour les « chaînes suivies », donc le kiosque
   utilise ta session du site web. Elle ne quitte jamais le Pi.)
3. Onglets **Display / Home Assistant / Printer** : langue, heures de nuit, capteurs, etc.

### Ajouter à l'écran d'accueil

- **iPhone** : Safari → Share → *Add to Home Screen* (ajouter à l'écran d'accueil). Marche en HTTP simple.
- **Android** : Chrome n'installe les applis web que si elles sont servies en HTTPS. En HTTP, utilise
  *Add to Home screen* (un raccourci), ou mets le panneau derrière du HTTPS (par ex. un reverse
  proxy ou Tailscale Serve) pour avoir l'appli complète et la coque hors ligne.

## Sécurité

| Qui | Comment il entre |
|-----|------------------|
| Navigateurs | Mot de passe du panneau → cookie de session de 30 jours (HttpOnly, SameSite=Lax) |
| Automatisations | Clé d'API : `Authorization: Bearer tvk_…` (onglet Security ; affichée une seule fois) |
| Le Pi lui-même | Les requêtes venant de localhost sont de confiance (pages de la télé, écouteur de télécommande) |

Les mots de passe sont hachés en PBKDF2 ; les jetons de session et la clé d'API sont stockés
uniquement sous forme de hachages SHA-256 dans `auth.json` (mode 600). La connexion est limitée
en débit par adresse. Les requêtes du navigateur vers l'API doivent porter un en-tête `X-TVK: 1`,
ce qui bloque les requêtes intersites. Le panneau est fait pour ton réseau local ; n'expose pas
le port 80 ni 8080 sur Internet.

## API

Base : `http://kanepe.local` (ou `:8080`). Si un mot de passe est défini, envoie l'en-tête de la clé d'API.
Chaque point d'accès accepte `GET` avec des paramètres de requête ou `POST` avec du JSON.

| Action | Chemin | Paramètres |
|--------|--------|-----------|
| Ouvrir une chaîne Kick | `/open_kick` | `channel` |
| Ouvrir la Nième chaîne en live | `/open_live` | `i` |
| Ouvrir n'importe quelle page web | `/open_url` | `url` |
| Écran d'accueil | `/go_home` | |
| Touche de télécommande | `/remote_key` | `key`: up, down, left, right, ok, back, pip |
| Activer/désactiver le PiP de l'imprimante | `/pip_toggle` | |
| Qualité du stream (POST) | `/api/quality` | `quality`: auto, 1080p60, 720p60, 480p… |
| Changer de profil (POST) | `/api/profile/switch` | `id` |
| État | `/status` | |
| Santé (sans authentification) | `/healthz` | |

```bash
curl -H "Authorization: Bearer $TVK_KEY" "http://kanepe.local/open_kick?channel=somechannel"
```

### Home Assistant

[`ha/configuration.yaml`](ha/configuration.yaml) contient des `rest_command`, un capteur d'état et
des capteurs template. Mets la clé dans `secrets.yaml` sous la forme
`kanepe_auth: "Bearer tvk_…"`.

## Comment ça marche

| Couche | Quoi | Lancé par |
|--------|------|-----------|
| Session | labwc (Wayland), connexion automatique | Raspberry Pi OS |
| Écran d'accueil | `kiosk.sh` → Chromium `--kiosk` sur `/display`, boucle de redémarrage | autostart de labwc |
| Streams | le contrôleur résout l'URL HLS (session streamlink chaude) → `play_kick.sh` → mpv (V4L2 H.264) | contrôleur |
| Bande de chaînes | deuxième fenêtre Chromium `/strip`, affichée/masquée avec `wlrctl` | contrôleur |
| PiP de l'imprimante | `ffplay` pour la webcam + une barre d'infos Chromium `/pip` | contrôleur |
| Contrôleur | `controller.py` : API HTTP + panneau sur :8080, CDP vers Chromium | `systemd --user` |
| Port 80 | `tv-kiosk-port80` : redirection nftables 80 → 8080 | service système |
| Télécommande | `remote_listener.py` : touches CEC → contrôleur | service système |
| Alimentation de la télé | `tv_power_monitor.sh` : CEC veille/allumage → arrêt/démarrage du navigateur | `systemd --user` |

La dernière chaîne ou page affichée est gardée dans `state.json` et restaurée après un plantage ou un redémarrage.

## Fichiers

| Fichier | Rôle |
|---------|------|
| `config.json` | Réglages et profils (créé à partir de `config.example.json` ; le panneau le modifie) |
| `profiles/<id>/kick_cookies.json` | La session Kick de ce profil (écrite par la connexion) |
| `auth.json` | Hachage du mot de passe du panneau, sessions, hachage de la clé d'API |

## Dépannage

```bash
systemctl --user status tv-kiosk-controller      # controller
journalctl --user -u tv-kiosk-controller -f
tail -f ~/kanepe/kiosk.log ~/kanepe/mpv.log   # or System → Logs in the panel
```

Les streams démarrent lentement (5 s ou plus) ? C'est souvent le DNS : le Pi attend des réponses
IPv6 (AAAA) qui n'arrivent jamais. Le service du contrôleur définit déjà
`RES_OPTIONS=single-request` ; pour corriger ça sur tout le Pi (NetworkManager) :

```bash
sudo nmcli connection modify "Wired connection 1" ipv4.dns-options single-request
sudo nmcli connection up "Wired connection 1"
```

Tu as oublié le mot de passe du panneau ? Sur le Pi : `rm ~/kanepe/auth.json` et redémarre le
contrôleur ; le panneau t'en demandera un nouveau.

## Licence

MIT
