# Установка хаба на NUC7 (Ubuntu)

Проверено на Ubuntu 22.04/24.04. Нужны: `ffmpeg`, Python 3.10+, Node.js 22+
(для POT-провайдера), `git`.

## 1. Пакеты

```bash
sudo apt update
sudo apt install -y ffmpeg python3-venv git curl
node --version        # нужен >= 22; если нет — NodeSource или Deno 2
```

## 2. Пользователь и каталог

```bash
sudo adduser --system --group --home /opt/koka koka
sudo mkdir -p /var/lib/koka /var/cache/koka
sudo chown -R koka:koka /var/lib/koka /var/cache/koka
sudo -u koka git clone <repo-url> /opt/koka
```

Если репозиторий переносится bundle-файлом:

```bash
sudo -u koka git clone /path/to/koka-tv.bundle /opt/koka
```

## 3. Python-окружение

```bash
cd /opt/koka
sudo -u koka python3 -m venv .venv
sudo -u koka .venv/bin/pip install -U pip
sudo -u koka .venv/bin/pip install -r server/requirements.txt
```

## 4. POT-провайдер (bgutil)

```bash
cd /opt/koka
sudo -u koka git clone --single-branch --branch 2.0.2 \
  https://github.com/Brainicism/bgutil-ytdlp-pot-provider.git bgutil
cd bgutil/server
sudo -u koka npm ci
sudo -u koka npx tsc
```

Плагин в окружение yt-dlp:

```bash
sudo -u koka /opt/koka/.venv/bin/pip install -U bgutil-ytdlp-pot-provider
```

Проверка, что yt-dlp видит провайдера:

```bash
sudo -u koka /opt/koka/.venv/bin/yt-dlp -v --simulate \
  'https://www.youtube.com/watch?v=dQw4w9WgXcQ' 2>&1 | grep -i 'pot'
# ожидается: PO Token Providers: bgutil:http-2.0.2 (external), ...
```

## 5. systemd

```bash
sudo cp /opt/koka/server/systemd/koka-hub.service /etc/systemd/system/
sudo cp /opt/koka/server/systemd/koka-pot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now koka-pot koka-hub
```

Проверка:

```bash
systemctl status koka-pot koka-hub --no-pager
curl -s http://127.0.0.1:8080/api/v1/health | python3 -m json.tool
```

Ожидается `"ok": true`, `"ready": true`, `"pot": true`, версия yt-dlp и строка ffmpeg.
`ready=false` означает, что yt-dlp отсутствует/не импортируется; `source_error`
содержит код (обычно `E_NO_YTDLP`).

## 6. Обновление yt-dlp

YouTube ломает извлечение регулярно; обновляйте yt-dlp ежедневно.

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
```

## 7. Сеть

```bash
sudo ufw allow from 192.168.1.0/24 to any port 8080 proto tcp
```

Хаб не должен быть доступен из интернета: это персональный сервер без
аутентификации. Для сужения CORS задайте `KOKA_CORS_ORIGINS` (список через
запятую); `*` оставлен для LAN-разработки.

VAAPI (опционально): `KOKA_VAAPI_DEVICE=/dev/dri/renderD128`; при ошибке
аппаратного кодирования transcode автоматически повторяется на libx264.

## 8. Проверка с другой машины

```bash
curl -s http://<nuc-ip>:8080/api/v1/health
curl -s 'http://<nuc-ip>:8080/api/v1/search?q=lofi'
```

Если поиск возвращает `E_AUTH` — проверьте, что `koka-pot` запущен, а затем
смените клиентов в `/etc/systemd/system/koka-hub.service`
(`KOKA_CLIENTS=tv_samsung,web_safari,android_vr,web`) и перезапустите хаб.

## 9. Диагностика

| Симптом | Причина | Действие |
|---|---|---|
| `"pot": false` | провайдер не слушает 4416 | `systemctl status koka-pot`, `curl 127.0.0.1:4416/ping` |
| `E_AUTH` в job | 403 / PO token / IP | проверить POT, сменить клиентов |
| `E_SOURCE` | видео удалено/geo | не ретраить |
| `E_PROBE` | ffmpeg выдал не тот кодек | смотреть лог job, проверить `-c copy` |
| `E_DISK` | кэш заполнен или файл больше лимита | `KOKA_CACHE_LIMIT_GB`, `cache.evict` |
| `E_TIMEOUT` | job превысил `KOKA_JOB_TIMEOUT_S` | увеличить лимит, проверить сеть |
| `E_BUSY` | очередь jobs заполнена | `KOKA_MAX_JOBS`, дождаться |
| `E_MISSING` | файл исчез после `ready` | повторить prepare |
| Медиа 404 | job не готов | `GET /api/v1/jobs/<id>` |
