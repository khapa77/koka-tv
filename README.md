# KOKA — YouTube client for Samsung UE49M5510 (Tizen 3.0)

Клиент-серверное приложение: хаб на NUC7 (Ubuntu) превращает YouTube в
H.264/AAC MP4, телевизор воспроизводит его через AVPlay по HTTP Range.

Ключевое ограничение железа: модель относится к группе **17TV_STANDARD (FHD)**.
В её официальной таблице 2017 года нет VP9 и Opus — только H.264 (до 1080p60),
HEVC, VP8 и AAC/AC-3/DD+. Поэтому сервер всегда отдаёт H.264 High@4.1 + AAC-LC;
VP9/AV1/Opus транскодируются. Подробности и источники — в `ARCHITECTURE.md`.

Статус: M1.2 — закрыты аудит-дефекты (жёсткий таймаут job, probe-preflight,
AVPlay guards, throttling, pin активного playback); добавлены detail/history/
favorites/channel/playlist, related, suggest, subtitles, SponsorBlock, SSE и
токен; 48 host-тестов. На телевизоре приложение ещё не запускалось: сначала
выполняется M0 — probe-WGT (`probe/`, `docs/M0_PROBE.md`).

## Состав

```
server/            FastAPI-хаб: yt-dlp, ffmpeg, SQLite, кэш, API, systemd
client/            WGT-клиент: ES5, HTML/CSS, AVPlay, D-pad
probe/             M0 probe-WGT: версия AVPlay, кодеки, клавиши, TLS
scripts/           генерация фикстур, сборка WGT, установка, публикация
server/tests/      host-тесты (unittest)
docs/              установка, испытания, API, GitHub
ARCHITECTURE.md    инженерное решение
```

## Быстрый старт без телевизора

```bash
make fixtures        # сгенерировать тестовые MP4/WebM/HLS через ffmpeg
make test            # 48 host-тестов: селектор, кэш, API, jobs, контракт
make dev             # хаб на http://0.0.0.0:8080 (stub-источник)
```

В другом терминале:

```bash
curl -s http://127.0.0.1:8080/api/v1/health
curl -s 'http://127.0.0.1:8080/api/v1/search?q=stub'
curl -s -X POST http://127.0.0.1:8080/api/v1/videos/stub1/prepare \
     -H 'Content-Type: application/json' -d '{"quality":"1080"}'
curl -s http://127.0.0.1:8080/api/v1/jobs/<job_id>
curl -sI http://127.0.0.1:8080/media/stub1/1080.mp4
```

Проверка Range:

```bash
curl -s -D - -o /dev/null -H 'Range: bytes=0-99' \
     http://127.0.0.1:8080/media/stub1/1080.mp4
# ожидается: HTTP/1.1 206 Partial Content, Content-Range: bytes 0-99/...
```

## Телевизор

```bash
# 1. Установить Tizen Studio, сертификат с DUID телевизора, Developer Mode.
# 2. Указать адрес хаба:
$EDITOR client/js/config.js         # KokaConfig.hub
$EDITOR probe/js/config.js          # ProbeConfig.hub (для M0)

scripts/gen_icons.sh
scripts/build_probe.sh && scripts/install_probe.sh   # M0, сначала это
scripts/build_client.sh && scripts/install_tv.sh     # после M0
```

TV по умолчанию: `192.168.1.189`, target `UE49M5510`; переопределяется
переменными `TV_IP` и `TV_TARGET`.

## Документация

- `ARCHITECTURE.md` — решение, ограничения платформы, медиапрофиль, риски.
- `docs/YOUTUBE_CLIENT_SERVER_PLAN.md` — полный план реализации client-server YouTube (этапы, доноры, API, тесты).
- `docs/INSTALL_HUB.md` — NUC7: venv, yt-dlp, bgutil POT, systemd.
- `docs/INSTALL_TV.md` — Tizen Studio, сертификат, сборка, установка, логи.
- `docs/M0_PROBE.md` — что проверить на телевизоре до основного кода.
- `docs/TESTING.md` — host-тесты и приёмочная матрица.
- `docs/API.md` — эндпоинты и ошибки.
- `docs/GITHUB.md` — как выложить репозиторий.

## Зависимости

Сервер: Python 3.10+, `fastapi>=0.115`, `starlette>=0.39` (Range в FileResponse),
`uvicorn`, `yt-dlp`, `ffmpeg`.
Переменные: `KOKA_MAX_JOBS` (16), `KOKA_JOB_TIMEOUT_S` (900),
`KOKA_VAAPI_DEVICE` (`/dev/dri/renderD128`, пусто — libx264),
`KOKA_CORS_ORIGINS` (`*` для LAN), `KOKA_API_TOKEN` (пусто — без токена).
POT-провайдер: Node.js 22+ (или Deno 2) и пакет `bgutil-ytdlp-pot-provider`.
Клиент: Tizen Studio CLI + Samsung-сертификат; на самом TV ничего ставить не нужно.

## Правовое

Загрузка видео с YouTube через yt-dlp нарушает Terms of Service YouTube.
Проект рассчитан на личное использование в домашней сети; не публикуйте хаб
в интернет. Лицензия кода — MIT (`LICENSE`).
