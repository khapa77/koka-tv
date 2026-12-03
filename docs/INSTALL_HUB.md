# Установка хаба на NUC7 (Ubuntu)

Проверено на Ubuntu 22.04/24.04. Нужны: `ffmpeg`, Python 3.10+,
Node.js 22+ (для POT-провайдера), `git`.

Обозначения:

- `<nuc-ip>` — статический IP NUC7 в LAN, например `192.168.1.10`;
- `<tv-ip>` — IP телевизора, например `192.168.1.189`;
- `<repo-url>` — `https://github.com/khapa77/koka-tv.git` (или SSH/bundle).

Схема:

```text
TV UE49M5510  --LAN HTTP :8080-->  NUC7 Koka Hub
                                      |-- yt-dlp + bgutil POT :4416
                                      |-- ffmpeg
                                      |-- SQLite /var/lib/koka
                                      `-- MP4 cache /var/cache/koka
```

Хаб не должен быть доступен из интернета: по умолчанию аутентификации нет.

## 0. Предварительные проверки

```bash
python3 --version       # >= 3.10
ffmpeg -version | head -1
node --version          # >= 22
git --version
```

## 1. Пакеты

```bash
sudo apt update
sudo apt install -y ffmpeg python3-venv python3-pip git curl ca-certificates
```

Node.js 22 на Ubuntu 22.04 — через NodeSource:

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
node --version
```

Если Node уже установлен и `node --version` >= 22, шаг можно пропустить.

## 2. Пользователь и каталоги

```bash
id koka >/dev/null 2>&1 || \
  sudo adduser --system --group --home /opt/koka koka

sudo mkdir -p /var/lib/koka /var/cache/koka
sudo chown -R koka:koka /var/lib/koka /var/cache/koka
```

## 3. Код

Публичный репозиторий:

```bash
sudo -u koka git clone <repo-url> /opt/koka
```

Приватный репозиторий — deploy key для пользователя `koka`:

```bash
sudo -u koka mkdir -p /opt/koka/.ssh
sudo -u koka ssh-keygen -t ed25519 -N '' -f /opt/koka/.ssh/id_ed25519
sudo -u koka cat /opt/koka/.ssh/id_ed25519.pub
# GitHub -> Settings -> Deploy keys -> Add (read-only)
sudo -u koka git clone git@github.com:khapa77/koka-tv.git /opt/koka
```

Bundle-файл:

```bash
sudo -u koka git clone /path/to/koka-tv.bundle /opt/koka
```

Проверка:

```bash
cd /opt/koka
git log -1 --oneline
ls server/koka client probe scripts
```

## 4. Python-окружение

```bash
cd /opt/koka
sudo -u koka python3 -m venv .venv
sudo -u koka .venv/bin/pip install -U pip
sudo -u koka .venv/bin/pip install -r server/requirements.txt

sudo -u koka .venv/bin/python -c \
  'import fastapi, starlette, uvicorn, yt_dlp; print("python deps ok")'
sudo -u koka .venv/bin/yt-dlp --version
```

`requirements.txt` поднимает `fastapi>=0.115`, `starlette>=0.39` — это
необходимо для Range/206 в `FileResponse`.

## 5. POT-провайдер bgutil

Без POT YouTube часто отдаёт `403`/`E_AUTH`.

```bash
cd /opt/koka
sudo -u koka git clone --single-branch --branch 2.0.2 \
  https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git bgutil

sudo -u koka bash -lc \
  'cd /opt/koka/bgutil/server && npm ci && npx tsc'
```

Плагин в venv:

```bash
sudo -u koka /opt/koka/.venv/bin/pip install -U bgutil-ytdlp-pot-provider
```

Проверка, что yt-dlp видит провайдера:

```bash
sudo -u koka /opt/koka/.venv/bin/yt-dlp -v --simulate \
  'https://www.youtube.com/watch?v=dQw4w9WgXcQ' 2>&1 | grep -i 'PO Token'
```

Ожидается:

```text
PO Token Providers: bgutil:http-2.0.2 (external)
```

Быстрая проверка без systemd:

```bash
sudo -u koka bash -lc \
  'cd /opt/koka/bgutil/server && node build/main.js --host 127.0.0.1 --port 4416' &
curl -s http://127.0.0.1:4416/ping; echo
kill %1 2>/dev/null || true
```

Если `build/main.js` нет — смотрите `npm ci`/`npx tsc`; чаще всего причина —
Node < 22 или отсутствие devDependencies.

## 6. systemd

```bash
sudo cp /opt/koka/server/systemd/koka-pot.service /etc/systemd/system/
sudo cp /opt/koka/server/systemd/koka-hub.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now koka-pot koka-hub
```

Проверка:

```bash
systemctl status koka-pot koka-hub --no-pager
sudo journalctl -u koka-pot -u koka-hub -n 80 --no-pager
ss -ltnp | grep -E ':8080|:4416'
```

`4416` должен слушать только `127.0.0.1`; `8080` — LAN-интерфейс.

## 7. Проверка хаба

```bash
curl -s http://127.0.0.1:8080/api/v1/health | python3 -m json.tool
```

Ожидаемо:

```json
{
  "ok": true,
  "ready": true,
  "source": "youtube",
  "source_error": null,
  "yt_dlp": "2026.…",
  "ffmpeg": "ffmpeg version 4.4…",
  "pot": true,
  "queue_active": 0,
  "queue_max": 16,
  "cache_bytes": 0,
  "cache_limit_bytes": 107374182400
}
```

- `ready=false` / `E_NO_YTDLP` — yt-dlp не импортируется;
- `pot=false` — не запущен `koka-pot` или неверный `KOKA_POT_URL`.

Поиск:

```bash
curl -s 'http://127.0.0.1:8080/api/v1/search?q=lofi' | python3 -m json.tool
```

Если `E_AUTH`:

```bash
sudo -u koka /opt/koka/.venv/bin/pip install -U yt-dlp
sudo systemctl restart koka-hub koka-pot
```

## 8. Проверка реального ролика

```bash
VIDEO=dQw4w9WgXcQ

curl -s -X POST "http://127.0.0.1:8080/api/v1/videos/$VIDEO/prepare" \
  -H 'Content-Type: application/json' \
  -d '{"quality":"1080"}' | python3 -m json.tool
```

Из ответа возьмите `job_id`:

```bash
curl -s "http://127.0.0.1:8080/api/v1/jobs/<job_id>" | python3 -m json.tool
```

Ждать `state=ready`. В ответе `quality` и `url` — **фактическая** высота,
а не обязательно запрошенная.

Проверка файла и Range:

```bash
curl -sI "http://127.0.0.1:8080/media/$VIDEO/1080.mp4"
curl -s -D - -o /dev/null \
  -H 'Range: bytes=0-99' \
  "http://127.0.0.1:8080/media/$VIDEO/1080.mp4"
```

Ожидается `200`/`206`, `Accept-Ranges: bytes`, `Content-Type: video/mp4`.
Если `404 E_NOT_READY` — job ещё не готов.

Лог job:

```bash
sudo journalctl -u koka-hub -n 120 --no-pager
```

## 9. Сеть и firewall

```bash
sudo ufw allow from 192.168.1.0/24 to any port 8080 proto tcp
sudo ufw status verbose
```

Не открывайте `4416` наружу и не делайте port-forward на `8080`.

CORS по умолчанию `*`. Для сужения:

```bash
sudo systemctl edit koka-hub
```

```ini
[Service]
Environment=KOKA_CORS_ORIGINS=http://<nuc-ip>:8001,http://localhost
```

```bash
sudo systemctl daemon-reload
sudo systemctl restart koka-hub
```

Если после сужения TV перестал ходить в API — временно верните `*`: origin
у Tizen WGT может быть `localhost` или `null`.

## 10. TV: сначала probe, потом клиент

Сборка WGT требует Tizen Studio CLI и Samsung-сертификат. Обычно это делается
на dev-машине, а не на NUC. Подробности — `docs/INSTALL_TV.md`.

Телевизор: Developer Mode включён, IP dev-машины добавлен в Host PC.

```bash
tizen version
sdb version
```

### 10.1. Probe (M0)

```bash
cd /path/to/koka-tv
TV_IP=<tv-ip> TV_TARGET=UE49M5510 scripts/build_probe.sh
TV_IP=<tv-ip> TV_TARGET=UE49M5510 scripts/install_probe.sh
sdb dlog | grep -E 'PROBE|Koka'
```

Probe проверяет AVPlay, кодеки, VP9-only/VP9+Opus, HLS, seek, две аудиодорожки,
TLS и клавиши. Без этого M0 не считается пройденным.

### 10.2. Клиент

Укажите адрес хаба до сборки:

```bash
cd /path/to/koka-tv
$EDITOR client/js/config.js
```

```js
var KokaConfig = {
  hub: 'http://<nuc-ip>:8080',
  token: '',                 // заполнить, если задан KOKA_API_TOKEN
  defaultQuality: '1080'
};
```

Сборка и установка:

```bash
TV_IP=<tv-ip> TV_TARGET=UE49M5510 scripts/build_client.sh
TV_IP=<tv-ip> TV_TARGET=UE49M5510 scripts/install_tv.sh
```

Логи:

```bash
sdb dlog | grep -E 'Koka|ERROR|AVPlay'
```

## 11. API-токен

По умолчанию токен пуст. Для включения:

```bash
sudo systemctl edit koka-hub
```

```ini
[Service]
Environment=KOKA_API_TOKEN=длинный-случайный-токен
```

```bash
sudo systemctl daemon-reload
sudo systemctl restart koka-hub
```

Тот же токен пропишите в `client/js/config.js` и пересоберите WGT.
`/media` и `/media/subs` токеном не защищены: AVPlay не умеет отправлять
заголовки. Поэтому хаб всё равно должен быть только в LAN.

## 12. VAAPI (опционально)

```bash
ls -l /dev/dri/renderD128
sudo usermod -aG render,video koka
sudo systemctl edit koka-hub
```

```ini
[Service]
Environment=KOKA_VAAPI_DEVICE=/dev/dri/renderD128
```

```bash
sudo systemctl daemon-reload
sudo systemctl restart koka-hub
```

Если устройства нет или VAAPI падает — оставьте `KOKA_VAAPI_DEVICE` пустым;
сервер откатится на libx264.

## 13. Ежедневное обновление yt-dlp

YouTube ломает извлечение регулярно.

`/etc/systemd/system/koka-update.service`:

```ini
[Unit]
Description=Update yt-dlp for Koka

[Service]
Type=oneshot
User=koka
ExecStart=/opt/koka/.venv/bin/pip install -U yt-dlp
ExecStartPost=/bin/systemctl restart koka-hub
```

`/etc/systemd/system/koka-update.timer`:

```ini
[Unit]
Description=Daily yt-dlp update

[Timer]
OnCalendar=*-*-* 04:17:00
Persistent=true

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now koka-update.timer
systemctl list-timers koka-update.timer --no-pager
```

## 14. Переменные окружения

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `KOKA_SOURCE` | `youtube` | `youtube` или `stub` |
| `KOKA_HOST` | `0.0.0.0` | адрес хаба |
| `KOKA_PORT` | `8080` | порт |
| `KOKA_DATA_DIR` | `/var/lib/koka` | SQLite, постеры, субтитры |
| `KOKA_CACHE_DIR` | `/var/cache/koka` | MP4-кэш |
| `KOKA_CACHE_LIMIT_GB` | `100` | лимит кэша |
| `KOKA_MAX_JOBS` | `16` | очередь jobs |
| `KOKA_JOB_TIMEOUT_S` | `900` | жёсткий deadline prepare |
| `KOKA_WORKERS` | `2` | параллельные job-воркеры |
| `KOKA_POT_URL` | `http://127.0.0.1:4416` | POT-провайдер |
| `KOKA_CLIENTS` | `tv_samsung,web_safari,android_vr,web` | клиенты yt-dlp |
| `KOKA_MAX_HEIGHT` | `1080` | максимальная высота |
| `KOKA_MAX_FPS` | `30` | максимальный fps |
| `KOKA_VAAPI_DEVICE` | пусто | VAAPI render node |
| `KOKA_CORS_ORIGINS` | `*` | CORS allowlist |
| `KOKA_API_TOKEN` | пусто | общий токен API |

## 15. Диагностика

| Симптом | Причина | Действие |
|---|---|---|
| `ready=false`, `E_NO_YTDLP` | yt-dlp не импортируется | `.venv/bin/yt-dlp --version`, переустановить requirements |
| `pot=false` | POT не слушает 4416 | `systemctl status koka-pot`, `curl 127.0.0.1:4416/ping` |
| `E_AUTH` / 403 | POT/клиент/IP | обновить yt-dlp, проверить POT, сменить `KOKA_CLIENTS` |
| `E_SOURCE` | видео удалено/geo | не ретраить |
| `E_NO_FORMAT` | нет H.264 в выдаче | смотреть лог job, проверить `KOKA_MAX_HEIGHT` |
| `E_MUX`/`E_TRANSCODE` | ffmpeg/VAAPI | `ffmpeg -version`, отключить VAAPI, лог job |
| `E_TIMEOUT` | job превысил deadline | увеличить `KOKA_JOB_TIMEOUT_S`, проверить сеть |
| `E_DISK` | кэш/лимит | `KOKA_CACHE_LIMIT_GB`, свободное место |
| `E_BUSY` | очередь заполнена | `KOKA_MAX_JOBS`, дождаться |
| `E_MISSING` | файл исчез после ready | повторить prepare |
| Медиа 404 | job не готов | `GET /api/v1/jobs/<id>` |
| TV не видит хаб | сеть/UFW/URL | `ss -ltnp`, `ufw status`, `client/js/config.js` |

## 16. Ограничения

- Хаб не публикуется в интернет: нет TLS и обязательной аутентификации.
- `KOKA_API_TOKEN` защищает `/api/v1`, но не `/media`/`/media/subs`.
- Реальный YouTube-просмотр должен быть подтверждён тестом
  `search → prepare → /media` и M0 на телевизоре; установка сама по себе
  этого не доказывает.
- Перед приёмкой запустите host-тесты:

```bash
cd /opt/koka
make fixtures
make test        # ожидается 48 тестов, OK
```
