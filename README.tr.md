<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
    <img src="docs/logo.png" alt="Kanepe" width="420">
  </picture>
</p>

<p align="center"><em>Raspberry Pi için kanepeden izlemeye göre tasarlanmış yayın kiosku.</em></p>

<p align="center"><a href="README.md">English</a> · <b>Türkçe</b> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.pt-BR.md">Português (Brasil)</a> · <a href="README.ru.md">Русский</a></p>

<p align="center">
  <a href="https://github.com/erenozkul/kanepe/releases/latest"><img src="https://badgen.net/github/tag/erenozkul/kanepe?label=release" alt="Son sürüm"></a>
  <a href="LICENSE"><img src="https://badgen.net/github/license/erenozkul/kanepe" alt="Lisans: MIT"></a>
</p>

TV'nin arkasındaki Raspberry Pi'yi oturma odası ekranına çevir. **Kick** canlı yayınlarını
ve ev panonu gösterir. **TV'nin kendi kumandasıyla** (HDMI-CEC) ve telefona uygun
bir web paneliyle yönetirsin.

- **Ana ekran**: Takip ettiklerinden kimlerin canlı olduğu (büyük önizleme, kart sırası,
  otomatik kayma), saat, hava durumu, Home Assistant sensörleri, Pi sağlık durumu.
  Geceleri loş bir saat.
- **Yayınlar** `mpv` ile donanım çözümlemeyle oynar ve yaklaşık 3 saniyede başlar;
  kopan yayın kendiliğinden yeniden bağlanır. Kumandada ◀ ▶ videonun üstünde bir
  kanal şeridi açar, OK kanalı değiştirir, BACK ana ekrana döner. Şeritte ▲ yayın
  kalitesini seçer (panelin kumanda sekmesinde de var). Yayın başlayınca bir
  "şu an oynuyor" kartı kimi izlediğini gösterir.
- **Bildirimler**: TV'de "X yayına girdi"; sağlık uyarıları (Pi çok ısındı, yayın
  sürekli kopuyor, kumanda servisi kapalı) seçtiğin Home Assistant bildirim hedeflerine gider.
- **Profiller**: evdeki herkesin kendi Kick hesabı, favorileri, ana ekran ayarları
  ve bildirimleri olur. TV açılınca "Kim izliyor?" diye sorar.
- **Yazıcı kamerası** resim içinde resim (PiP) olarak, Klipper/Moonraker yazıcı baskı yaparken
  görünür. İlerlemeyi, kalan süreyi, katmanı ve sıcaklıkları gösterir; baskının nasıl
  bittiğini de söyler.
  Baskı bitince TV'de ve Home Assistant'ta bildirim alırsın.
- **Web paneli** (telefonuna uygulama olarak kurulabilir): kumanda, kanallar, Kick girişi,
  ayarlar, Home Assistant, güvenlik, loglar. Favoriler, ana ekran sensörleri ve bildirim
  hedefleri listeden seçilir, elle yazılmaz. İngilizce ve Türkçe.

![TV ana ekranı: takip ettiklerinden canlı olanlar, hava durumu, sensörler](docs/screenshots/tv-home.jpg)

İzlerken ◀ ▶ tuşlarına basarak yayının üstünde kanal şeridini aç:

![Yayının üstünde kanal şeridi](docs/screenshots/tv-strip.jpg)

Web paneli, telefonda ve bilgisayarda:

![Telefonda panel: kumanda, Kick girişi, ekran ayarları](docs/screenshots/panel-phone.jpg)

![Bilgisayarda panel](docs/screenshots/panel-desktop.jpg)

<sub>Ekran görüntülerinde uydurma kanallar kullanıldı.</sub>

## Gereksinimler

- Raspberry Pi OS (Bookworm veya daha yeni, masaüstü / labwc) yüklü Raspberry Pi 4/5
- Herhangi bir HDMI girişinde HDMI-CEC destekleyen bir TV (kumanda için; diğer her şey
  bu olmadan da çalışır)
- Bir Kick hesabı (takip edilen kanallar listesi için oturumun gerekir)

## Kurulum

```bash
git clone https://github.com/erenozkul/kanepe.git ~/kanepe
cd ~/kanepe && ./install.sh
```

Betik paketleri, bir Python venv'ini, servisleri ve labwc kiosk oturumunu kurar.
Sonra masaüstü otomatik girişini aç (`sudo raspi-config` → System → Auto login),
yeniden başlat ve telefonunda `http://kanepe.local` adresini (ya da Pi'nin IP adresini) aç.
Kurulum, yeni bir Pi'ye `kanepe` adını verir. Seninkinin zaten başka bir adı varsa
panel `http://<o-ad>.local` adresindedir. 80 numaralı port, panelin kendi 8080 portuna
yönlendirilir; 8080 de çalışmaya devam eder.

Var olan bir Pi'nin adını `kanepe` yapmak için (`oldname` yerine şimdiki adını yaz):

```bash
sudo hostnamectl set-hostname kanepe && sudo sed -i 's/\boldname\b/kanepe/g' /etc/hosts && sudo systemctl restart avahi-daemon
```

## İlk çalıştırma

1. **Panele bir parola belirle.** Parola belirlenene kadar panel ve API tüm ağına
   açıktır. Önce bunu yap.
2. **Kick → Kick ile giriş yap.** kick.com, Pi üzerinde ekransız (headless) bir tarayıcıda açılır ve
   panele yansıtılır: resme dokun, altındaki kutuya yaz, Gönder'e bas.
   2FA çalışır. Kick seni kabul edince oturum Pi'ye kaydedilir ve tarayıcı kapanır.
   (Kick'in herkese açık API'sinde "takip edilen kanallar" ucu yok, bu yüzden kiosk
   web sitesi oturumunu kullanır. Oturum Pi'den dışarı çıkmaz.)
3. **Ekran / Home Assistant / Yazıcı kamerası** sekmeleri: dil, gece saatleri, sensörler vb.

### Ana ekrana ekle

- **iPhone**: Safari → Paylaş → *Ana Ekrana Ekle*. Düz HTTP üzerinden de çalışır.
- **Android**: Chrome, web uygulamalarını yalnızca HTTPS üzerinden kurar. HTTP'de
  *Ana ekrana ekle* (kısayol) seçeneğini kullan. Tam uygulama ve çevrimdışı kabuk için
  paneli HTTPS arkasına koy (örneğin bir ters proxy ya da Tailscale Serve).

## Güvenlik

| Kim | Nasıl giriyor |
|-----|---------------|
| Tarayıcılar | Panel parolası → 30 günlük oturum çerezi (HttpOnly, SameSite=Lax) |
| Otomasyonlar | API anahtarı: `Authorization: Bearer tvk_…` (Güvenlik sekmesi; bir kez gösterilir) |
| Pi'nin kendisi | localhost'tan gelen istekler güvenilir sayılır (TV sayfaları, kumanda dinleyicisi) |

Parolalar PBKDF2 ile özetlenir. Oturum belirteçleri ve API anahtarı yalnızca SHA-256
özeti olarak `auth.json` içinde saklanır (mod 600). Giriş denemeleri adres başına
sınırlıdır. API'ye giden tarayıcı istekleri `X-TVK: 1` başlığını taşımak zorundadır;
bu, siteler arası istekleri engeller. Panel ev ağın için tasarlandı; 80 ya da 8080
portunu internete açma.

## API

Taban: `http://kanepe.local` (veya `:8080`). Parola belirlendiyse API anahtarı başlığını gönder.
Her uç nokta, sorgu parametreleriyle `GET` ya da JSON ile `POST` kabul eder.

| İşlem | Yol | Parametreler |
|-------|-----|--------------|
| Bir Kick kanalı aç | `/open_kick` | `channel` |
| N. canlı kanalı aç | `/open_live` | `i` |
| Herhangi bir web sayfası aç | `/open_url` | `url` |
| Ana ekran | `/go_home` | |
| Kumanda tuşu | `/remote_key` | `key`: up, down, left, right, ok, back, pip |
| Yazıcı PiP penceresini aç/kapat | `/pip_toggle` | |
| Yayın kalitesi (POST) | `/api/quality` | `quality`: auto, 1080p60, 720p60, 480p… |
| Profil değiştir (POST) | `/api/profile/switch` | `id` |
| Durum | `/status` | |
| Sağlık (kimlik doğrulamasız) | `/healthz` | |

```bash
curl -H "Authorization: Bearer $TVK_KEY" "http://kanepe.local/open_kick?channel=somechannel"
```

### Home Assistant

[`ha/configuration.yaml`](ha/configuration.yaml) içinde `rest_command`'lar, bir durum sensörü ve
şablon sensörleri var. Anahtarı `secrets.yaml` içine şöyle yaz:
`kanepe_auth: "Bearer tvk_…"`.

## Nasıl çalışır

| Katman | Ne | Kim başlatır |
|--------|----|--------------|
| Oturum | labwc (Wayland), otomatik giriş | Raspberry Pi OS |
| Ana ekran | `kiosk.sh` → `/display` üzerinde Chromium `--kiosk`, yeniden başlatma döngüsü | labwc autostart |
| Yayınlar | controller HLS URL'sini çözer (sıcak streamlink oturumu) → `play_kick.sh` → mpv (V4L2 H.264) | controller |
| Kanal şeridi | ikinci Chromium penceresi `/strip`, `wlrctl` ile gösterilir/gizlenir | controller |
| Yazıcı PiP penceresi | web kamerası için `ffplay` + Chromium bilgi çubuğu `/pip` | controller |
| Controller | `controller.py`: HTTP API + :8080'de panel, Chromium'a CDP | `systemd --user` |
| 80 portu | `tv-kiosk-port80`: nftables ile 80 → 8080 yönlendirmesi | sistem servisi |
| Kumanda | `remote_listener.py`: CEC tuşları → controller | sistem servisi |
| TV gücü | `tv_power_monitor.sh`: CEC bekleme/açık → tarayıcıyı durdur/başlat | `systemd --user` |

En son gösterilen kanal/sayfa `state.json` içinde tutulur ve çökme ya da yeniden başlatmadan sonra geri yüklenir.

## Dosyalar

| Dosya | Amaç |
|-------|------|
| `config.json` | Ayarlar ve profiller (`config.example.json` dosyasından oluşturulur; paneli bunu düzenler) |
| `profiles/<id>/kick_cookies.json` | O profilin Kick oturumu (girişle yazılır) |
| `auth.json` | Panel parolası özeti, oturumlar, API anahtarı özeti |

## Sorun giderme

```bash
systemctl --user status tv-kiosk-controller      # controller
journalctl --user -u tv-kiosk-controller -f
tail -f ~/kanepe/kiosk.log ~/kanepe/mpv.log   # or System → Logs in the panel
```

Yayınlar geç mi başlıyor (5 sn veya daha fazla)? Çoğu zaman sebep DNS'tir: Pi, hiç
gelmeyen IPv6 (AAAA) yanıtlarını bekler. Controller servisi zaten
`RES_OPTIONS=single-request` ayarlıdır. Tüm Pi için düzeltmek istersen (NetworkManager):

```bash
sudo nmcli connection modify "Wired connection 1" ipv4.dns-options single-request
sudo nmcli connection up "Wired connection 1"
```

Panel parolasını mı unuttun? Pi üzerinde `rm ~/kanepe/auth.json` yap ve controller'ı
yeniden başlat; panel yeni bir parola ister.

## Lisans

MIT
