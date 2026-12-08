<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
    <img src="docs/logo.png" alt="Kanepe" width="420">
  </picture>
</p>

<p align="center"><em>Стрим-киоск для Raspberry Pi: смотри всё с дивана.</em></p>

<p align="center"><a href="README.md">English</a> · <a href="README.tr.md">Türkçe</a> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.pt-BR.md">Português (Brasil)</a> · <b>Русский</b></p>

<p align="center">
  <a href="https://github.com/erenozkul/kanepe/releases/latest"><img src="https://badgen.net/github/tag/erenozkul/kanepe?label=release" alt="Последний релиз"></a>
  <a href="LICENSE"><img src="https://badgen.net/github/license/erenozkul/kanepe" alt="Лицензия: MIT"></a>
</p>

Поставь Raspberry Pi за телевизор, и он станет экраном для гостиной: трансляции **Kick**
и домашняя панель. Управлять можно **родным пультом телевизора** (HDMI-CEC) и
веб-панелью, удобной с телефона.

- **Домашний экран**: кто из твоих подписок сейчас в эфире (большое превью, ряд карточек,
  автопрокрутка), часы, погода, датчики Home Assistant, состояние Pi. Ночью часы
  приглушаются.
- **Стримы** идут в `mpv` с аппаратным декодированием и стартуют примерно за 3 секунды.
  Если поток оборвался, он переподключается сам. Кнопки ◀ ▶ на пульте открывают полосу
  каналов поверх видео, OK переключает, BACK возвращает на главный экран. ▲ на полосе
  выбирает качество потока (это же есть на вкладке пульта в панели). Когда стрим
  запускается, показывается карточка «сейчас идёт» с именем стримера.
- **Уведомления**: «X в эфире» на телевизоре. Предупреждения о здоровье системы (Pi
  перегрелся, стрим постоянно обрывается, сервис пульта упал) приходят на выбранные
  тобой notify-цели Home Assistant.
- **Профили**: у каждого в доме свой аккаунт Kick, свои избранные, настройки домашнего
  экрана и уведомления. При включении телевизор спрашивает "Who's watching?" («Кто
  смотрит?»).
- **Камера принтера** в режиме «картинка в картинке», пока принтер на Klipper/Moonraker
  печатает: с прогрессом, оставшимся временем, слоем и температурами. После печати
  показывает, чем она закончилась.
  Когда печать заканчивается, приходит уведомление на телевизор и в Home Assistant.
- **Веб-панель** (можно установить как приложение на телефон): пульт, каналы, вход в
  Kick, настройки, Home Assistant, безопасность, логи. Избранные, датчики на домашнем
  экране и notify-цели выбираются из списков, а не вводятся руками. Интерфейс на
  английском и турецком (английский и турецкий).

![Домашний экран ТВ: кто из подписок в эфире, погода, датчики](docs/screenshots/tv-home.jpg)

Нажми ◀ ▶ во время просмотра, и поверх стрима появится полоса каналов:

![Полоса каналов поверх стрима](docs/screenshots/tv-strip.jpg)

Веб-панель на телефоне и на компьютере:

![Панель на телефоне: пульт, вход в Kick, настройки экрана](docs/screenshots/panel-phone.jpg)

![Панель на компьютере](docs/screenshots/panel-desktop.jpg)

<sub>На скриншотах вымышленные каналы.</sub>

## Что нужно

- Raspberry Pi 4/5 с Raspberry Pi OS (Bookworm или новее, рабочий стол / labwc)
- Телевизор с HDMI-CEC на любом входе HDMI (нужен для пульта; всё остальное работает
  и без него)
- Аккаунт Kick (списку подписок нужна твоя сессия)

## Установка

```bash
git clone https://github.com/erenozkul/kanepe.git ~/kanepe
cd ~/kanepe && ./install.sh
```

Скрипт ставит пакеты, виртуальное окружение Python, сервисы и киоск-сессию labwc. Потом
включи автовход в рабочий стол (`sudo raspi-config` → System → Auto login), перезагрузи
Pi и открой на телефоне `http://kanepe.local` (или IP-адрес Pi).
Установщик называет чистую Pi `kanepe`. Если у твоей уже другое имя, панель будет по
адресу `http://<that-name>.local`. Порт 80 перенаправляется на собственный порт панели
8080, и он тоже по-прежнему работает.

Чтобы переименовать уже настроенную Pi в `kanepe` (замени `oldname` на её текущее имя):

```bash
sudo hostnamectl set-hostname kanepe && sudo sed -i 's/\boldname\b/kanepe/g' /etc/hosts && sudo systemctl restart avahi-daemon
```

## Первый запуск

1. **Задай пароль панели.** Пока пароля нет, панель и API открыты для всей твоей сети.
   Поэтому сделай это первым делом.
2. **Kick → Sign in with Kick** (войти через Kick). kick.com открывается в headless-браузере
   на Pi и зеркалится в панель: нажми на картинку, введи текст в поле под ней, нажми
   Send. 2FA работает. Как только Kick тебя пустит, сессия сохранится на Pi, а браузер
   закроется. (В публичном API Kick нет метода для «подписок», поэтому киоск использует
   твою сессию на сайте. Она не покидает Pi.)
3. Вкладки **Display / Home Assistant / Printer**: язык, ночные часы, датчики и так далее.

### Добавление на главный экран

- **iPhone**: Safari → Share → *Add to Home Screen*. Работает и по обычному HTTP.
- **Android**: Chrome ставит веб-приложения только с HTTPS. По HTTP используй
  *Add to Home screen* (это ярлык). Или поставь панель за HTTPS (например, через
  обратный прокси или Tailscale Serve), чтобы получить полноценное приложение и
  офлайн-оболочку.

## Безопасность

| Кто | Как попадает внутрь |
|-----|---------------------|
| Браузеры | Пароль панели → cookie сессии на 30 дней (HttpOnly, SameSite=Lax) |
| Автоматизации | API-ключ: `Authorization: Bearer tvk_…` (вкладка Security; показывается один раз) |
| Сама Pi | Запросы с localhost считаются доверенными (страницы ТВ, слушатель пульта) |

Пароли хешируются через PBKDF2. Токены сессий и API-ключ хранятся только как хеши
SHA-256 в `auth.json` (права 600). Число попыток входа с одного адреса ограничено.
Запросы браузера к API должны содержать заголовок `X-TVK: 1`, это блокирует
межсайтовые запросы. Панель рассчитана на домашнюю сеть: не открывай порт 80 или 8080
в интернет.

## API

База: `http://kanepe.local` (или `:8080`). Если задан пароль, передавай заголовок с
API-ключом. Каждый метод принимает `GET` с параметрами в запросе или `POST` с JSON.

| Действие | Путь | Параметры |
|----------|------|-----------|
| Открыть канал Kick | `/open_kick` | `channel` |
| Открыть N-й канал в эфире | `/open_live` | `i` |
| Открыть любую веб-страницу | `/open_url` | `url` |
| Домашний экран | `/go_home` | |
| Кнопка пульта | `/remote_key` | `key`: up, down, left, right, ok, back, pip |
| Включить/выключить PiP принтера | `/pip_toggle` | |
| Качество стрима (POST) | `/api/quality` | `quality`: auto, 1080p60, 720p60, 480p… |
| Сменить профиль (POST) | `/api/profile/switch` | `id` |
| Статус | `/status` | |
| Здоровье (без авторизации) | `/healthz` | |

```bash
curl -H "Authorization: Bearer $TVK_KEY" "http://kanepe.local/open_kick?channel=somechannel"
```

### Home Assistant

В [`ha/configuration.yaml`](ha/configuration.yaml) есть `rest_command`, сенсор статуса и
шаблонные сенсоры. Положи ключ в `secrets.yaml` так:
`kanepe_auth: "Bearer tvk_…"`.

## Как это устроено

| Слой | Что | Кто запускает |
|------|-----|---------------|
| Сессия | labwc (Wayland), автовход | Raspberry Pi OS |
| Домашний экран | `kiosk.sh` → Chromium `--kiosk` на `/display`, цикл перезапуска | автозапуск labwc |
| Стримы | контроллер получает HLS-адрес (прогретая сессия streamlink) → `play_kick.sh` → mpv (V4L2 H.264) | контроллер |
| Полоса каналов | второе окно Chromium `/strip`, показывается и скрывается через `wlrctl` | контроллер |
| PiP принтера | `ffplay` для веб-камеры + информационная панель в Chromium `/pip` | контроллер |
| Контроллер | `controller.py`: HTTP API + панель на :8080, CDP к Chromium | `systemd --user` |
| Порт 80 | `tv-kiosk-port80`: перенаправление nftables 80 → 8080 | системный сервис |
| Пульт | `remote_listener.py`: клавиши CEC → контроллер | системный сервис |
| Питание ТВ | `tv_power_monitor.sh`: CEC standby/on → остановить/запустить браузер | `systemd --user` |

Последний показанный канал или страница хранится в `state.json` и восстанавливается
после сбоя или перезагрузки.

## Файлы

| Файл | Назначение |
|------|------------|
| `config.json` | Настройки и профили (создаётся из `config.example.json`; панель редактирует его) |
| `profiles/<id>/kick_cookies.json` | Сессия Kick этого профиля (пишется при входе) |
| `auth.json` | Хеш пароля панели, сессии, хеш API-ключа |

## Решение проблем

```bash
systemctl --user status tv-kiosk-controller      # controller
journalctl --user -u tv-kiosk-controller -f
tail -f ~/kanepe/kiosk.log ~/kanepe/mpv.log   # or System → Logs in the panel
```

Стримы стартуют медленно (5 секунд и больше)? Часто виноват DNS: Pi ждёт ответы IPv6
(AAAA), которые не приходят. Сервис контроллера уже ставит
`RES_OPTIONS=single-request`. Чтобы исправить это для всей Pi (NetworkManager):

```bash
sudo nmcli connection modify "Wired connection 1" ipv4.dns-options single-request
sudo nmcli connection up "Wired connection 1"
```

Забыл пароль панели? На Pi выполни `rm ~/kanepe/auth.json` и перезапусти
контроллер. Панель попросит задать новый пароль.

## Лицензия

MIT
