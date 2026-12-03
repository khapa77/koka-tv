# План реализации client-server YouTube для Koka

**Версия:** 1.0  
**Дата:** 2026-12-03  
**База:** `670f7a2` (M1.1: hub + Tizen WGT + probe)  
**Связанные документы:** `ARCHITECTURE.md`, `docs/API.md`, `docs/M0_PROBE.md`, `docs/TESTING.md`

Документ описывает полный путь от текущего M1.1 до рабочего YouTube-клиента
на UE49M5510 (Tizen 3.0, Chromium M47) с сервером на NUC7. Это план, а не
отчёт о выполнении: пункты, уже реализованные в M1.1, помечены `[есть]`.

---

## 1. Цель и границы

**Цель:** домашний YouTube-клиент, управляемый пультом, с поиском, каталогом,
историей, избранным, возобновлением просмотра и воспроизведением через
нативный AVPlay. Сервер готовит совместимый медиафайл и отдаёт его по HTTP
Range; телевизор не знает про yt-dlp, VP9, Opus и PO-токены.

**Входит в план:**

- серверный resolver/Downloader на yt-dlp + POT;
- очередь заданий, кэш, подготовка MP4;
- JSON API и SSE/поллинг прогресса;
- WGT-клиент на ES5: home, search, detail, player, history, favorites,
  settings, channel/playlist (этап 2);
- субтитры и SponsorBlock (опционально);
- probe и приёмочные испытания на TV;
- эксплуатация на NUC7.

**Не входит:**

- 4K/HDR, VP9/AV1/Opus как целевые кодеки;
- MSE/hls.js/dash.js на телевизоре;
- Cobalt/YouTube TV web UI (на 2017 модели его нет);
- публикация хаба в интернет;
- обход DRM и платного контента;
- мобильные приложения и Android TV.

**Ключевое ограничение:** 17TV_STANDARD (FHD) — H.264 High@4.1 +
AAC-LC, до 1920×1080. VP9, Opus и AV1 на этом телевизоре не являются
целевыми; сервер обязан привести любой источник к этому профилю.

---

## 2. Принятые решения

| Решение | Обоснование | Следствие |
|---|---|---|
| Серверная подготовка медиа | M47 не тянет MSE-стек YouTube; AVPlay не умеет VP9/Opus | yt-dlp + ffmpeg на NUC7, клиент получает готовый MP4 |
| Progressive MP4 + HTTP Range — основной режим | Детерминированный seek, известная длительность, документированная поддержка | HLS — только резерв после M0/T6 |
| Один поток H.264/AAC на качество | Простота кэша и AVPlay | Ключ кэша `video_id/height`, фактическая высота |
| ES5 без сборщика | M47; меньше точек отказа | concat/minify, только `var`/функции/IIFE |
| Никакого Cobalt/YouTube UI | 2017 TV и закрытый runtime | Свой UI, свои экраны |
| Jobs переживают клиент | Подготовка длится дольше навигации | SQLite + очередь + SSE/поллинг |
| LAN-only | Персональный сервер без auth | UFW, bind, опциональный токен в phase 2 |

---

## 3. Готовые проекты: что взять и что не брать

Лицензии проверены по GitHub API на 2026-12-03. **MIT-код можно адаптировать
с сохранением notices; GPL-код нельзя копировать в MIT-проект без смены
лицензии.** GPL-репозитории ниже используются как источник идей, интерфейсов
и тестовых сценариев, а не как донор кода.

| Проект | Лицензия | Проверен на | Что взять | Что не брать |
|---|---|---|---|---|
| [JellyLean](https://github.com/MaCHeaMaRoBi/JellyLean) | MIT | 2017 TV, Tizen 3 | ES5-структура `js/app.js`, `js/ui.js`, `js/player.js`, `js/screens/*`, focus/remote, AVPlay lifecycle, CSS | Jellyfin API, Quick Connect, SyncPlay, большие экраны каталога |
| [TizenSmartTube](https://github.com/giilc/TizenSmartTube) | MIT | Tizen 6.5 (не 3.0) | AVPlay state machine, `src/formats.mjs` (нормализация форматов), `src/provider.mjs` (таймауты/валидация), SponsorBlock, субтитры | HLS.js/dash.js/MSE, ESM-сборку, предположения о Tizen 6.5 |
| [TizenTube-old-tizen](https://github.com/numbereleven-a/TizenTube-old-tizen) | GPL-3.0 | Tizen 2.4 / 3.0 (M5550 и др.) | Только идеи: standalone WGT, обработка клавиш, Tizen 3-совместимость, упаковка | Код (GPL), Cobalt/YouTube TV UI, прокси-сервис |
| [TizenTube](https://github.com/reisxd/TizenTube) | GPL-3.0 | Tizen 3+ | Референс поведения YouTube на Tizen, SponsorBlock, ключи | Код, Cobalt, TizenBrew-модуль |
| [SushyDev/tizen-youtube](https://github.com/SushyDev/tizen-youtube) | GPL-3.0 | Tizen 5.0+ | Ничего для 2017; только наблюдения о Cobalt | Cobalt, Tizen 5+ |
| [OmegaTube](https://github.com/IIyn/omegatube) | GPL-3.0 | Tizen 6+ | Референс нативного плеера/демуксера | C#/C++/NaCl, нативный стек |
| [TizenTube 2.4 Native](https://github.com/numbereleven-a/TizenTube-2.4-Native) | GPL-3.0 | Tizen 2.4 | Референс native-плеера | NaCl/ESPlayer, не WGT |
| [yt-dlp-dashboard](https://github.com/lymakara-dev/yt-dlp-dashboard) | MIT | self-hosted | FastAPI + встроенный yt-dlp, async job queue, WebSocket, persistent history, структура `backend/app/{jobs,queue,db,broker,routers}` | React-фронтенд, Telegram, lyrics |
| [keif/ytdl](https://github.com/keif/ytdl) | MIT | self-hosted | FastAPI app factory, SSE, очередь, crash recovery, retry, SQLite, `ytdl/{queue,events_bus,runtime,workers}.py` | CLI/React UI, лишние интеграции |
| [yt-dlp-web](https://github.com/samrtulethtb/yt-dlp-web) | MIT | self-hosted | Минимальный probe/download API, простая валидация URL | UI и модель заданий целиком |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Unlicense | — | Resolver, форматы, PO-токены, субтитры | — |
| [bgutil-ytdlp-pot-provider](https://github.com/Brainicism/bgutil-ytdlp-pot-provider) | проверить в репозитории | — | HTTP POT-провайдер на 127.0.0.1:4416 | Встраивание в код; использовать как сервис |
| SponsorBlock API | условия API | — | Сегменты sponsor/intro/outro | Не включать по умолчанию без согласия |

### 3.1. Что именно адаптировать

**JellyLean (MIT), клиент:**

- `js/player.js` — порядок AVPlay `open → setListener → setDisplayRect →
  seekTo(callback) → prepareAsync → play`, восстановление, watchdog;
- `js/ui.js` / `js/app.js` — карточки, focus, D-pad, экранная клавиатура;
- `js/screens/*` — структура экранов и переходов; в Koka уже есть свои
  `home/search/player/settings`, поэтому переносить только паттерны;
- `config.xml` — не копировать привилегию `avplay` (с 2015 она не нужна),
  но сверить `tv.inputdevice`, `access origin`, `hwkey-event`.

**TizenSmartTube (MIT), плеер:**

- `src/player.mjs` — обработка `onerror`, `onbuffering*`,
  `oncurrentplaytime`, `onstreamcompleted`, таймауты;
- `src/formats.mjs` — представление форматов (height/fps/codec) и выбор
  пользователем; в Koka выбор делает сервер, клиенту нужны только labels;
- `src/provider.mjs` — таймауты и валидация ответов; в Koka это делает hub;
- SponsorBlock skip по `seekTo`, субтитры, OSD — перенести идеи в ES5.
- **Не брать** `hls-player.mjs`, `dash-player.mjs`, `adaptive.mjs`:
  M47 и AVPlay-профиль несовместимы с этим путём.

**TizenTube-old-tizen / TizenTube (GPL):**

- изучить, как они обходят ограничения Tizen 3 (клавиши, fullscreen,
  фокус, поведение WGT), но не копировать код;
- если когда-либо понадобится GPL-код, проект должен быть перелицензирован
  в GPL-3.0; текущая лицензия Koka — MIT.

**yt-dlp-dashboard / keif-ytdl (MIT), сервер:**

- `jobs.py`/`queue.py` — очередь, состояния, отмена, ретраи;
- `events_bus.py`/WebSocket — прогресс вместо частого polling;
- `db.py` — история заданий, восстановление после рестарта;
- `routers/*` — разделение API по доменам, схемы, тесты;
- `cookies.py`/`export-cookies.sh` — только если появится вход YouTube.

---

## 4. Целевая архитектура

```
                         YouTube / googlevideo
                                   |
                         yt-dlp + bgutil POT
                                   |
+---------------------------------------------------------------+
| KOKA HUB (NUC7, Ubuntu)                                        |
|                                                                |
|  FastAPI :8080                                                 |
|    /api/v1/*  JSON, SSE                                        |
|    /media/*   MP4, Range                                       |
|                                                                |
|  resolver -> job queue -> ffmpeg (remux/transcode) -> verify   |
|       |             |                         |                |
|    SQLite        process pool             media cache          |
|  (metadata,      (hard timeout)          (LRU, .tmp, fsync)    |
|   jobs, state)                                                 |
+-----------------------------+----------------------------------+
                              | HTTP/1.1 LAN, без TLS
                              v
+---------------------------------------------------------------+
| KOKA TV (UE49M5510, Tizen 3.0, Chromium M47)                   |
|  WGT ES5                                                       |
|  Router / Focus / Home / Search / Detail / Player / Settings   |
|  webapis.avplay  H.264 + AAC, progressive MP4                   |
+---------------------------------------------------------------+
```

**Почему так:** сервер — единственное место, где допустимы yt-dlp, POT,
ffmpeg и перекодирование. TV остаётся тонким клиентом: JSON + MP4 Range.
Это снижает требования к M47 и позволяет менять извлечение YouTube без
переустановки WGT.

---

## 5. Сервер

### 5.1. Модули

| Модуль | Файл (план) | Ответственность |
|---|---|---|
| HTTP/API | `server/koka/app.py` | Роуты, CORS, ошибки, статика |
| Конфиг | `server/koka/config.py` | env, лимиты, пути, VAAPI |
| БД | `server/koka/db.py` | SQLite WAL, метаданные, jobs, прогресс, кэш-индекс |
| Источник | `server/koka/sources.py` | yt-dlp, цепочка клиентов, форматы, POT |
| Выбор форматов | `server/koka/select.py` | height-first, AVC/AAC, лимиты |
| Медиа | `server/koka/media.py` | remux, transcode, verify, scale/fps |
| Кэш | `server/koka/cache.py` | publish, fsync, LRU, protect |
| Jobs | `server/koka/jobs.py` | очередь, состояния, deadline, отмена |
| События | `server/koka/events.py` (новый) | SSE/WS прогресса |
| Субтитры | `server/koka/subtitles.py` (новый) | VTT, языки, кэш |
| SponsorBlock | `server/koka/sponsorblock.py` (новый) | сегменты, TTL |
| Каталог | `server/koka/catalog.py` (новый) | related/channel/playlist |
| Метрики | `server/koka/metrics.py` (новый) | фазы job, cache hit, ошибки |

### 5.2. API v1

Уже есть: `/health`, `/search`, `/trending`, `/videos/{id}`,
`/videos/{id}/prepare`, `/jobs/{id}`, `/media/{id}/{height}.mp4`,
`/thumb/{id}`, `/progress/{id}`, `/history`, `/favorites`.

Добавить в план:

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/v1/suggest?q=` | поисковые подсказки (опционально) |
| GET | `/api/v1/videos/{id}/related` | похожие видео |
| GET | `/api/v1/channels/{id}` | канал и последние видео |
| GET | `/api/v1/playlists/{id}` | плейлист и элементы |
| GET | `/api/v1/jobs/{id}/events` | SSE прогресса; polling остаётся fallback |
| DELETE | `/api/v1/jobs/{id}` | отмена задания |
| GET | `/api/v1/subtitles/{id}?lang=` | WebVTT |
| GET | `/api/v1/sponsor/{id}` | сегменты SponsorBlock |
| GET/PUT | `/api/v1/settings` | настройки клиента/сервера |
| GET | `/api/v1/health` | расширить: очередь, кэш, POT, версия yt-dlp |

**Контракт ошибок:** `{error:{code,message,retryable}}`; коды `E_SOURCE`,
`E_AUTH`, `E_NO_FORMAT`, `E_DL`, `E_MUX`, `E_PROBE`, `E_DISK`, `E_TIMEOUT`,
`E_BUSY`, `E_MISSING`, `E_NO_YTDLP`, `E_CANCELLED`.

**Media URL:** `/media/{video_id}/{height}.mp4`, height — фактически
подготовленная высота. Range/HEAD обязательны; ETag стабилен (не менять
mtime при LRU-touch).

### 5.3. Данные

| Таблица | Поля (минимум) |
|---|---|
| `videos` | id, title, channel_id, duration_ms, published, thumb, meta_json, updated_at |
| `channels` | id, title, thumb, meta_json, updated_at |
| `playlists` | id, title, channel_id, meta_json, updated_at |
| `playlist_items` | playlist_id, video_id, position |
| `jobs` | id, video_id, quality, state, progress, eta_s, error, path, created_at, updated_at |
| `cache` | key, path, size, created_at, last_access |
| `progress` | video_id, position_ms, duration_ms, updated_at |
| `favorites` | video_id, added_at |
| `subscriptions` | channel_id, added_at (phase 2) |
| `subtitles` | video_id, lang, path, updated_at |
| `sponsor_segments` | video_id, category, start_ms, end_ms, updated_at |
| `settings` | key, value |

Индексы: `videos.updated_at`, `jobs(video_id,quality,state)`,
`progress.updated_at`, `cache.last_access`.

### 5.4. Очередь и задания

Состояния:

```
queued -> resolving -> downloading -> muxing -> verifying -> ready
   \-> cancelled
   \-> failed(code)
```

Требования:

- **hard deadline**: prepare выполняется в дочернем процессе
  (`multiprocessing.Process`/process pool); по `KOKA_JOB_TIMEOUT_S` процесс
  убивается, job переходит в `failed/E_TIMEOUT`; текущая реализация с
  `threading.Timer` не прерывает зависший extractor — это Stage 0;
- single-flight на `(video_id, requested_height)`;
- `KOKA_MAX_JOBS` ограничивает очередь; при переполнении — `429/E_BUSY`;
- при старте: `queued/resolving/downloading/muxing/verifying` → `failed/E_RESTART`
  (или requeue, если задание идемпотентно);
- отмена: kill process group, удалить workdir, `cancelled`;
- прогресс: не чаще 1 раза/с, SSE; polling 1–2 с как fallback;
- ETA считается по elapsed/progress, не обещается как точная.
- ключ кэша — фактическая высота, а не запрошенная.

### 5.5. Медиа-пайплайн

1. `extract_info` с клиентами `tv_samsung → web_safari → android_vr → web+POT`
   (порядок уточнять по факту; каждый клиент даёт свой набор форматов).
2. Выбор: максимальная высота ≤ запрошенной и ≤1080; при равной высоте AVC;
   60 fps — только через transcode с ограничением 30 fps.
3. Скачивание видео+аудио, merge в MP4.
4. Remux `-c copy -movflags +faststart`; при `E_MUX` — transcode.
5. Transcode: libx264 `veryfast crf 20` или VAAPI; scale до 1920×1080,
   fps 30, yuv420p; AAC-LC 160k 48 кГц stereo.
6. Verify: h264 High/Main/Baseline, level ≤4.1, ≤1920×1080, ≤60 fps,
   ≤20 Мбит/с, AAC-LC 44.1/48 кГц ≤2 канала; audio обязателен (или
   осознанно разрешить silent).
7. Публикация: `<cache>/.tmp` → fsync → rename в `<cache>/<id>/<height>.mp4`;
   index в SQLite; evict после публикации с protect ключа; не удалять
   активную выдачу.

**Почему не HLS:** HLS fMP4 — резерв; включать только если T6 на TV
покажет холодный старт >15 с или seek в MP4 окажется нестабильным.
`EXT-X-PLAYLIST-TYPE` и `EXT-X-INDEPENDENT-SEGMENTS` на Tizen 3.0 не
использовать.

### 5.6. Кэш и диск

- лимит `KOKA_CACHE_LIMIT_GB`, LRU по atime;
- временные файлы только в `<cache>/.tmp`, не учитываются в LRU;
- `evict` защищает публикуемый ключ и активные выдачи;
- после evict удалять строки `cache`;
- при старте сверять индекс с файлами;
- постеры: отдельный лимит, negative cache, один fetch на id.

---

## 6. Клиент

### 6.1. Экраны

| Экран | MVP | Позже |
|---|---|---|
| Home | «Продолжить», «В тренде», «Избранное» | подписки, recommendations |
| Search | клавиатура, результаты, история запросов | подсказки |
| Detail | title/channel/duration/thumb, «Смотреть», избранное | описание, related, главы |
| Player | AVPlay, OSD, pause, seek ±10, resume, quality | субтитры, SponsorBlock, аудиодорожки |
| History | список, удаление | фильтры |
| Favorites | список, удаление | — |
| Settings | hub URL, качество, health | тема, размер OSD |
| Channel/Playlist | — | phase 2 |

### 6.2. Модули

- `core.js` — XHR с таймаутом/ретраями/abort, утилиты;
- `api.js` — обёртки `/api/v1`;
- `focus.js` — геометрический D-pad, index/focusIndex/unregister;
- `router.js` — стек, `go/replace/back/setParams`, сохранение focus;
- `keyboard.js` — экранная клавиатура (латиница/кириллица);
- `ui.js` — карточки, строки, статусы, toast, очередь постеров;
- `player.js` — AVPlay state machine;
- `screens/*` — экраны;
- `subtitles.js` — VTT overlay/AVPlay external subtitles;
- `sponsorblock.js` — пропуск сегментов.

### 6.3. AVPlay lifecycle

Обязательный порядок:

```
open -> setListener -> setDisplayRect -> seekTo(callback) -> prepareAsync -> play
```

Требования:

- `prepareAsync`, не `prepare`;
- `seekTo` асинхронен: не вызывать другие API до callback;
- watchdog: нет `oncurrentplaytime` 15 с при PLAYING → recover;
- `onerror` → recover с сохранением позиции, не более 3 попыток;
- retries сбрасываются после 30 с стабильной игры;
- `onstreamcompleted` → `stop()` → PUT progress → back;
- медиа-клавиши регистрируются через `tizen.tvinputdevice.registerKey`;
- при выходе — PUT progress до `stop()`;
- никаких синхронных вызовов AVPlay без try/catch.

### 6.4. Производительность UI

- DOM ≤ 1500 узлов; строки по 20 карточек; виртуализация — phase 2;
- постеры 320×180, не более 4–6 одновременных загрузок;
- анимации только opacity/transform 200 мс;
- цель 30 fps на 2017 SoC;
- XHR search/video — 30–45 с, job polling — 5–8 с, progress — 8 с.

---

## 7. Этапы реализации

Оценки — инженерные дни, не календарь; зависят от доступа к TV и состояния
YouTube.

### Stage 0. Закрытие аудита M1.1 — 2–3 дня

| Задача | Файлы | Критерий |
|---|---|---|
| Жёсткий deadline job через process isolation | `server/koka/jobs.py`, `sources.py` | job при зависшем extractor уходит в `E_TIMEOUT`, процесс убит |
| Probe HTTP-preflight фикстур | `probe/js/probe.js` | 404/сеть не даёт PASS для VP9 |
| try/catch вокруг AVPlay open/listener/display/prepare | `client/js/player.js` | исключение → fatal overlay, не вечный спиннер |
| Троттлинг progress и prune | `jobs.py`, `app.py`, `db.py` | ≤1 записи/с; prune не на каждом PUT |
| Защита активной выдачи от evict | `cache.py`, `app.py` | воспроизводимый файл не удаляется |
| CORS/allowlist или токен | `app.py`, `config.py` | TV работает, посторонний origin — нет |
| Тесты на timeout/queue/EXDEV/probe false-PASS | `server/tests/*` | новые тесты (48) падают на старом коде |

**Выход:** аудит-дефекты закрыты, M0 можно запускать без ложных выводов.

### Stage 1. M0 на телевизоре — 1–2 дня (зависит от доступа)

- собрать probe WGT, установить, снять dlog;
- проверить AVPlay version, object element, MP4/720p, HLS, VP9-only,
  VP9+Opus, две аудиодорожки, seek, TLS, медиа-клавиши;
- зафиксировать `docs/M0_RESULTS.md`.

**Критерий:** есть измерения, а не `[H]`; решение по progressive/HLS
подтверждено. Если TV недоступен — этап блокирует только TV-часть,
backend/client можно вести на stub.

### Stage 2. Backend contract — 3–4 дня

- выделить `api/`-роутеры и схемы (по образцу keif/ytdl, MIT);
- SSE `/jobs/{id}/events` + fallback polling;
- отмена job, `DELETE`;
- related/channel/playlist endpoints (каталог);
- subtitles + SponsorBlock endpoints;
- настройки, health с очередью/кэшем/POT;
- контрактные тесты API и ошибок.

**Критерий:** клиент может работать только через документированный API;
stub-режим покрывает все экраны.

### Stage 3. Клиент: оболочка и библиотека — 4–5 дней

- detail screen, history, favorites, настройки;
- router/focus/params, сохранение позиции;
- очередь постеров, пустые состояния, ошибки;
- Chromium smoke + stub hub.

**Критерий:** навигация 200 нажатий без потерь фокуса; T2–T4.

### Stage 4. Плеер, субтитры, SponsorBlock — 4–5 дней

- AVPlay lifecycle и recovery (по JellyLean/TizenSmartTube);
- resume, seek, качество, аудио;
- WebVTT: `setExternalSubtitlePath` или DOM-overlay (решить после M0);
- SponsorBlock: загрузка сегментов, skip, настройка;
- медиа-клавиши, OSD, обработка ошибок.

**Критерий:** T6–T13; воспроизведение 2 ч без OOM; seek ≤1,5 с.

### Stage 5. YouTube-функции — 3–5 дней

- channel/playlist screens;
- related videos;
- история запросов, подписки (локальные);
- при необходимости — cookies для age/private; не OAuth в MVP;
- DeArrow/Return YouTube Dislike — опционально.

**Критерий:** каталог и плейлисты работают; API не разрастается без тестов.

### Stage 6. Приёмка на TV — 3–5 дней

T1–T20 из `ARCHITECTURE.md`, плюс:

- M0-факты;
- 20 роликов LRU;
- kill -9 hub;
- обрыв Wi-Fi;
- 2-часовой soak;
- WGT signing/install.

**Критерий:** матрица PASS/FAIL/NOT TESTED, без «предположительно».

### Stage 7. Эксплуатация и hardening — 2–3 дня

- systemd hardening, TimeoutStopSec, UFW;
- метрики/логи, daily yt-dlp update;
- backup SQLite, cache cleanup;
- README/API/runbook;
- optional token/auth.

**Итого:** ~20–30 инженерных дней при наличии TV; backend и client можно
вести параллельно после Stage 0.

---

## 8. Матрица функций

| Функция | MVP | Phase 2 |
|---|---|---|
| Поиск | да | подсказки |
| Тренды | да | — |
| Метаданные/постеры | да | — |
| Подготовка/кэш | да | prewarm |
| Воспроизведение MP4 | да | HLS fallback по T6 |
| Resume/история | да | синхронизация |
| Избранное | да | — |
| Качество | 1080/720/480 | auto |
| Субтитры | phase 2 | выбор языка |
| SponsorBlock | phase 2 | категории |
| Каналы/плейлисты | phase 2 | подписки |
| YouTube login | нет | cookies по необходимости |
| 4K/HDR | нет | нет |

---

## 9. Тестирование

### 9.1. Host

- unit: select/cache/jobs/media/verify/DB;
- API contract: все коды ошибок, Range/HEAD/ETag, `(0,0)`, favorites;
- jobs: single-flight, recovery, hard timeout, queue limit, cancel;
- media: remux, transcode VP9→AVC, VAAPI fallback, verify negative cases;
- cache: EXDEV, evict protect, traversal, disk limit.

### 9.2. Client

- Chromium smoke со stub hub: home/search/detail/player error/retry/Back;
- focus: 200 нажатий, возврат фокуса;
- XHR: timeout/retry/abort;
- ES5 syntax (`scripts/check_js.sh`) + по возможности Acorn ecmaVersion 5;
- отсутствие JS-ошибок в консоли.

### 9.3. TV

- T1–T20;
- probe: object element, seek, tracks, VP9-only/VP9+Opus, TLS;
- 2-часовой soak;
- реальный пульт, все медиа-клавиши;
- визуальная проверка картинки (probe не заменяет глаза).

### 9.4. Failure injection

- yt-dlp 403/PO, нет формата, диск полон, ffmpeg timeout;
- hub kill -9 во время playback;
- TV Wi-Fi off 10 с;
- битый MP4 в кэше;
- удалённый ролик;
- очередь 16 jobs.

---

## 10. Безопасность и эксплуатация

- хаб слушает LAN; UFW `allow from 192.168.1.0/24 to port 8080`;
- CORS — allowlist TV-origin или токен; не `*` в продакшене;
- POT-порт 4416 только 127.0.0.1;
- никаких секретов/cookies в git;
- systemd: `Restart=on-failure`, `TimeoutStopSec`, `NoNewPrivileges`,
  `PrivateTmp` (с учётом workdir), `ReadWritePaths`;
- daily `pip install -U yt-dlp` + restart, smoke `/health`;
- SQLite backup, cache prune;
- логи без URL с токенами.

---

## 11. Риски

| Риск | Вероятность | Смягчение |
|---|---|---|
| YouTube меняет extraction/nsig | высокая | daily update, `/health`, fallback clients |
| PO-токен/403 | высокая | bgutil, cookies, смена клиента |
| Нет AVC 1080p | средняя | transcode VP9/AV1, 720p fallback |
| AVPlay не любит progressive seek | средняя | T6/T7, HLS fallback |
| Tizen 3 TLS AES-256 | средняя | HTTP LAN, AES-128-GCM |
| 2017 SoC не тянет UI | средняя | DOM budget, 30 fps, virtualization |
| WGT signing/DUID | средняя | сертификат, `tizen install` |
| CORS/auth | низкая в LAN | allowlist/token, UFW |
| ToS YouTube | постоянная | личное использование, LAN-only |

---

## 12. Что не делать

- не тащить hls.js/dash.js/MSE на M47;
- не запускать yt-dlp на телевизоре;
- не использовать Cobalt/YouTube TV UI;
- не обещать 4K/HDR/VP9;
- не делать OAuth Google в MVP;
- не копировать GPL-код в MIT-проект;
- не публиковать хаб в интернет;
- не считать probe-страницу доказательством видимой картинки.

---

## 13. Источники и лицензии

- JellyLean — MIT — https://github.com/MaCHeaMaRoBi/JellyLean
- TizenSmartTube — MIT — https://github.com/giilc/TizenSmartTube
- TizenTube — GPL-3.0 — https://github.com/reisxd/TizenTube
- TizenTube-old-tizen — GPL-3.0 — https://github.com/numbereleven-a/TizenTube-old-tizen
- SushyDev/tizen-youtube — GPL-3.0 — https://github.com/SushyDev/tizen-youtube
- OmegaTube — GPL-3.0 — https://github.com/IIyn/omegatube
- TizenTube 2.4 Native — GPL-3.0 — https://github.com/numbereleven-a/TizenTube-2.4-Native
- yt-dlp-dashboard — MIT — https://github.com/lymakara-dev/yt-dlp-dashboard
- keif/ytdl — MIT — https://github.com/keif/ytdl
- yt-dlp-web — MIT — https://github.com/samrtulethtb/yt-dlp-web
- yt-dlp — Unlicense — https://github.com/yt-dlp/yt-dlp
- bgutil POT provider — https://github.com/Brainicism/bgutil-ytdlp-pot-provider
- Samsung AVPlay — https://developer.samsung.com/smarttv/develop/guides/multimedia/media-playback/using-avplay.html
- Samsung AVPlay API — https://developer.samsung.com/smarttv/develop/api-references/samsung-product-api-references/avplay-api.html
- Samsung 2017 Video Specs — https://developer.samsung.com/smarttv/develop/specifications/media-specifications/2017-tv-video-specifications.html
- Starlette Range (0.39.0) — https://starlette.dev/release-notes/

---

## 14. Первые задачи (можно брать в работу)

1. Stage 0: process-isolated job deadline + тест с зависшим source.
2. Stage 0: HTTP-preflight probe + тест «404 не PASS».
3. Stage 0: try/catch AVPlay open/prepareAsync + fatal overlay.
4. Stage 1: `server/koka/events.py` SSE и `DELETE /jobs/{id}`.
5. Stage 1: `subtitles.py`/`sponsorblock.py` с TTL-кэшем.
6. Stage 2: `detail.js` и `history.js` на существующем API.
7. Stage 3: M0 probe на UE49M5510; заполнить `docs/M0_RESULTS.md`.
8. Stage 4: AVPlay seek через callback и субтитры.
9. Stage 6: WGT signing/install, T1–T20.

После Stage 0 и M0 план можно уточнить по фактическим измерениям; до этого
все утверждения о поведении TV остаются `[H]`.
