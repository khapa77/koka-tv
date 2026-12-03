# KOKA — клиент-серверное приложение YouTube для Samsung UE49M5510 (Tizen 3.0)

Инженерное решение: архитектура, медиапрофиль, протокол, сборка, испытания.

## 0. Статус документа и границы проверки

Документ подготовлен 2026-12-01 на хосте RackNeRd-2 (Linux 5.4, x86_64, KVM).

Проверено фактически:

- прочитана документация Samsung Developer для 2017 TV: видеоспецификации 17TV_STANDARD, General Specifications (потоковые движки, HLS-теги, MSE/EME), Web Engine Specifications, AVPlay API, Playback Using AVPlay, Adaptive Streaming, Creating Certificates, Command Line Interface;
- проверена документация yt-dlp по PO-токенам и выбору форматов (состояние на 2026-12);
- на хосте: ffmpeg 4.2.7 (libx264, h264_vaapi, h264_nvenc), Node 22.23.5, sdb и Tizen Studio отсутствуют;
- сетевой путь к телевизору 192.168.1.189 с этого хоста отсутствует: `ping` — 100% потерь. Хост находится в сетях 192.3.28.0/27 и 192.168.194.0/24.

Не проверено: ничего на самом телевизоре. Измерений на UE49M5510 не проводилось. Любое утверждение о поведении TV, которого нет в документации Samsung, помечено [H] и вынесено в раздел 8 как гипотеза, требующая проверки probe-приложением (раздел 7.2).

Реализация: `server/` (FastAPI, yt-dlp, ffmpeg), `client/` (WGT, ES5, AVPlay), `probe/` (M0), `scripts/`, `docs/`. Быстрый старт и состав — в `README.md`.

Метки:

- [S] — документация Samsung Developer (ссылка в разделе 10);
- [X] — свойство Chromium/веб-платформы, следующее из номера движка M47;
- [H] — гипотеза, не подтверждённая ни документацией, ни измерением;
- [И] — измерение (в этом документе отсутствуют, кроме проверок хоста).

## 1. Ограничения платформы, определяющие решение

| Параметр | Значение для UE49M5510 | Источник | Следствие для проекта |
|---|---|---|---|
| Модельная группа | 17TV_STANDARD (FHD) | [S] таблица 17TV_STANDARD | применима строка FHD, не PREMIUM |
| ОС / веб-движок | Tizen 3.0 / Chromium M47 | [S] Web Engine Specifications | синтаксис и API — уровень Chrome 47 |
| JavaScript | ES5 (ES6-матрица Samsung неполна: `Promise` отмечен только для 2026, хотя Chromium 47 его поддерживает) | [S] + [X] | сборка в ES5, без async/await, optional chaining, классов, модулей |
| CSS Grid | нет (появился в Chrome 57) | [X] | только flexbox и absolute-позиционирование |
| Flexbox `gap` | нет (Chrome 84) | [X] | отступы через margin/padding |
| CSS Custom Properties | нет (Chrome 49) | [X] | значения инлайнятся на этапе сборки |
| Fetch API | документирован как поддерживаемый с 2017 | [S] | всё равно XHR: не проверено на прошивке |
| TLS AES-256-GCM | документировано «No» для Tizen 3.0 | [S] | HTTPS к серверу может не установиться; медиа — по HTTP в LAN |
| HLS | версия 7, fMP4 с Tizen 3.0 | [S] | HLS как резервный режим допустим |
| HLS-теги | `EXT-X-MAP` — да (3.0), `EXT-X-BYTERANGE` — да (2.4), `EXT-X-I-FRAME-STREAM-INF` — да (2.4), `EXT-X-PLAYLIST-TYPE` — **нет**, `EXT-X-INDEPENDENT-SEGMENTS` — **нет** | [S] | плейлист не помечать как VOD; не использовать независимые сегменты |
| Видеокодеки 17TV_STANDARD | H.264 BP/MP/HP до 1920×1080@60, 20 Мбит/с; HEVC Main10 1080p; VP8 (WebM); **VP9 в таблице отсутствует** | [S] | VP9-потоки YouTube не воспроизводятся; нужен AVC или transcode |
| Аудиокодеки | AAC, HE-AAC, AC-3, DD+, DTS, MP3, WMA, LPCM; **Opus отсутствует** | [S] | Opus-дорожки YouTube не годятся; нужен AAC |
| H.264 | High@4.1, без FMO/ASO/RS | [S] | профиль и уровень при transcode фиксированы |
| MSE/EME | MSE CR 12.11.2015, EME WD 04.02.2016, Widevine 2.08, PlayReady 2.5 | [S] | DRM-контент YouTube (фильмы) недоступен; hls.js на M47 нецелесообразен |
| Плеер | AVPlay, API с Tizen 2.3; версия API для 2017 — 1.0 (внешний источник) | [S] + [H] | использовать только методы, документированные с 2.3/2.4 |
| Формат приложения | WGT, подпись Samsung author + distributor с DUID | [S] | сборка через Tizen Studio CLI, установка `tizen install` |

Ключевой вывод: **единственный гарантированный медиапрофиль — MP4/H.264 High@4.1 + AAC-LC, до 1920×1080@60, до 20 Мбит/с.** Всё, что не укладывается, приводится к нему на сервере. Любая попытка отдать телевизору VP9/AV1/Opus — это отказ playback, а не «возможная деградация».

Второй вывод: VP9 отсутствует именно у 17TV_STANDARD. У 17TV_PREMIUM (UHD) VP9 есть, у 17AV_BD — тоже. Нельзя переносить спецификацию Premium на этот телевизор: модель 49M5510 — FHD-группа.

## 2. YouTube как источник: что реально доступно

### 2.1 Форматы

| itag | Контейнер | Кодек | Разрешение | Пригодность для TV |
|---|---|---|---|---|
| 137 | MP4 | avc1.640028 | 1920×1080 | да, целевой |
| 299 | MP4 | avc1.64002A | 1920×1080@60 | да, если есть 60 fps |
| 136 | MP4 | avc1 | 1280×720 | да |
| 140 | M4A | mp4a.40.2 (AAC-LC) | — | да, целевой звук |
| 96 | MP4 (HLS) | avc1 + mp4a | 1920×1080 | да, но HLS-вариант нестабилен (A/B) |
| 248 | WebM | vp9 | 1920×1080 | нет (VP9 не в спецификации FHD-группы) |
| 399 | MP4 | av01 | 1920×1080 | нет |
| 251 | WebM | opus | — | нет |

Наличие 137 подтверждается текущими выдачами yt-dlp (format 137 = 1080p AVC, 299 = 1080p60 AVC). Это не контракт YouTube: для части роликов AVC-вариант может отсутствовать, а HLS-формат 96 — участвовать в A/B-тесте и исчезать. Селектор формата обязан иметь резервную ветку transcode.

### 2.2 PO-токены и клиенты yt-dlp

По документации yt-dlp (2026-12): GVS PO-токен требуется для клиентов `web`, `mweb`, `tv_simply`, `web_music`, `web_creator`, `android`, `ios`; не требуется для `tv`, `web_embedded`, `android_vr`; HLS-форматы клиента `web_safari` сейчас не требуют GVS-токена. Клиент `tv` без cookies отдаёт форматы с DRM. Рекомендуемый путь — провайдер токенов `bgutil-ytdlp-pot-provider` (HTTP-сервис на 127.0.0.1:4416 + плагин в окружении yt-dlp), а не ручное извлечение токенов: YouTube привязывает токен к video_id.

Практическая цепочка клиентов на сервере: `tv_samsung` → `web_safari` (HLS) → `android_vr` → `web` + POT. Смена клиента — это смена источника форматов, а не «ещё один ретрай»: у них разные наборы кодеков и разные требования к токену.

### 2.3 Правовая оговорка

Скачивание видео с YouTube через yt-dlp нарушает Terms of Service YouTube. Это осознанное решение владельца устройства; в коде оно не маскируется. Раздача — только внутри домашней LAN, без публикации наружу. Официальное приложение YouTube на 2017 TV существует и работает через Cobalt; проект KOKA его не заменяет юридически, а реализует другой пользовательский сценарий.

## 3. Архитектура

```
                    YouTube (Innertube, googlevideo)
                              |
                              v
+-------------------------------------------------------------+
| KOKA HUB (NUC7, Ubuntu)                                      |
|                                                              |
|  FastAPI (uvicorn, :8080)                                    |
|    /api/v1/*   JSON                                          |
|    /media/*    MP4, HTTP Range                               |
|                                                              |
|  Catalog/Search ---- Metadata ---- Playback state (SQLite)   |
|        |                                                      |
|  Resolver (yt-dlp) --> Job queue --> ffmpeg (remux/transcode)|
|        |                                   |                  |
|  POT provider (bgutil, :4416)         Cache (LRU, ext4)      |
+---------------------------+----------------------------------+
                            |  HTTP/1.1, LAN, без TLS
                            v
+-------------------------------------------------------------+
| KOKA TV (UE49M5510)                                          |
|  WGT, ES5, HTML/CSS                                          |
|  Router / Focus engine / Catalog / Search / Player           |
|  webapis.avplay  (H.264 + AAC, progressive MP4)              |
+-------------------------------------------------------------+
```

Разделение обязанностей не меняется относительно задания, но появляется третья сущность — **job**: подготовка медиафайла асинхронна и переживает перезапуск клиента.

Потоки:

1. **Просмотр каталога/поиск** — синхронный запрос, ответ из кэша метаданных (SQLite), TTL 6 ч.
2. **Подготовка** — POST создаёт job, клиент показывает прогресс, опрашивает статус; при готовности получает URL.
3. **Воспроизведение** — AVPlay открывает `http://<hub>:8080/media/<id>/<quality>.mp4`, сервер отдаёт файл с поддержкой Range.
4. **Прогресс** — PUT каждые 10 с и при выходе; сервер хранит позицию и «просмотрено».

Почему подготовка на сервере, а не в клиенте: M47 не имеет ни MSE-стека для DASH YouTube, ни производительности для демуксинга; AVPlay умеет только контейнеры и кодеки из раздела 1. Телевизор не должен знать про VP9, nsig и PO-токены.

## 4. Сервер

### 4.1 Стек

| Компонент | Выбор | Обоснование |
|---|---|---|
| HTTP | FastAPI + uvicorn | async, Range через `FileResponse`, простая схема API |
| Извлечение | yt-dlp (Python API, pinned) | единственный поддерживаемый инструмент с nsig/POT/клиентами |
| Токены | bgutil-ytdlp-pot-provider, HTTP на 127.0.0.1:4416 | не требует браузера, работает headless |
| Медиа | ffmpeg 6.x/7.x | remux без перекодирования, VAAPI-транскод |
| БД | SQLite (WAL) | один хост, один пользователь, без администрирования |
| Кэш | файлы на ext4 + LRU по atime | Range отдаётся напрямую, без проксирования |
| Процессы | systemd units: koka-hub, koka-pot | перезапуск, журнал в journald |
| Обновления | таймер: `pip install -U yt-dlp` раз в сутки, рестарт hub | YouTube ломает извлечение регулярно |

Python 3.10+, зависимости: fastapi, starlette>=0.39 (Range), uvicorn, yt-dlp,
httpx, pydantic. Docker не требуется и не рекомендуется: NUC7 и так несёт ffmpeg и POT-провайдер.

### 4.2 Резолвер

Вход: video_id, желаемое качество. Выход: нормализованный медиафайл в кэше.

Шаги:

1. `extract_info(url, download=False)` с цепочкой клиентов. Кэш метаданных 6 ч.
2. Выбор форматов:
   - сначала максимальная доступная высота ≤ запрошенной и ≤1080;
   - при равной высоте предпочитается AVC (без transcode), иначе лучший VP9/AV1
     и включается transcode;
   - 60 fps допускается только через transcode с ограничением 30 fps;
   - звук: `ba[acodec^=mp4a]`, предпочтение 140; Opus → transcode.
3. Скачивание: `--concurrent-fragments 4`, отдельные файлы video/audio, `--no-playlist`.
4. Проверка: `ffprobe` — кодек, профиль, уровень, pix_fmt, sample_rate, channels, duration. Файл с несоответствием не публикуется.
5. Публикация: файл готовится в `<cache>/.tmp/` (на той же ФС), `fsync`,
   атомарный `rename` в `cache/<key>/`, запись в БД.

Ключ кэша: `<video_id>/<height>`, где height — **фактически выбранная** высота
(а не запрошенная). Повторный запрос того же ключа идемпотентен: параллельные
`prepare` схлопываются блокировкой в `JobManager` (single process).

### 4.3 Пайплайн и состояния

```
queued -> resolving -> downloading -> muxing -> verifying -> ready
                 \-> failed(code)  (ретраи 2, затем код)
```

Коды ошибок: `E_SOURCE` (удалено/geo), `E_AUTH` (403/PO), `E_NO_FORMAT`, `E_DL`, `E_MUX`, `E_PROBE`, `E_DISK`, `E_TIMEOUT`, `E_BUSY` (очередь), `E_MISSING` (файл пропал после ready).

Ретраи: `E_AUTH` — смена клиента с повторным извлечением форматов; `E_DL` — повтор; `E_MUX` — повтор с transcode; `E_SOURCE` — без ретрая.

### 4.4 Формат отдачи: сравнение

| Вариант | Плюсы | Минусы | Совместимость 2017 |
|---|---|---|---|
| A. Progressive MP4 (faststart), Range | точный seek, известна длительность, ±8x, минимум движущихся частей | нужен полный файл до старта | документировано, целевой |
| B. HLS VOD fMP4 | старт после первых сегментов, несколько аудиодорожек | `EXT-X-PLAYLIST-TYPE` не поддерживается, seek ограничен готовыми сегментами, I-frame playlist для trick play | поддерживается, но сложнее |
| C. DASH fMP4 | адаптивность, SegmentBase | нет выигрыша при одном качестве, лишний манифест | поддерживается |
| D. MSE + hls.js | не зависит от AVPlay | M47 + SoC 2017, память, нет 4K | рискованно, не использовать |

Решение: **A — основной режим**. B — резервный, включается только если измеренная задержка старта на длинных роликах превысит порог (раздел 7.4). C и D не используются.

Компенсация задержки A:

- prewarm при фокусе карточки (`GET /api/v1/videos/{id}?prewarm=1`) — не реализован в 0.1.1, следующий этап;
- параллельное скачивание видео и звука, `-c copy` (remux идёт быстрее реального времени на порядок);
- кэш: повторный запуск — мгновенный;
- для роликов длиннее 30 мин клиент показывает прогресс подготовки с ETA, а не «чёрный экран».

### 4.5 ffmpeg

Remux (основной путь, без потерь):

```bash
ffmpeg -hide_banner -y \
  -i video.mp4 -i audio.m4a \
  -map 0:v:0 -map 1:a:0 \
  -c copy -movflags +faststart \
  -metadata:s:v:0 language=und \
  out.mp4
```

`+faststart` обязателен: без него `moov` окажется в конце и seek до полной загрузки невозможен.

Transcode (только при отсутствии AVC):

```bash
ffmpeg -hide_banner -y -i in.webm \
  -c:v libx264 -preset veryfast -crf 20 \
  -profile:v high -level 4.1 -pix_fmt yuv420p \
  -c:a aac -b:a 160k -ac 2 -ar 48000 \
  -movflags +faststart out.mp4
```

VAAPI-вариант для NUC7 (Kaby Lake, H.264 encode):

```bash
ffmpeg -hide_banner -y -vaapi_device /dev/dri/renderD128 \
  -i in.webm \
  -vf 'format=nv12,hwupload' \
  -c:v h264_vaapi -qp 22 -profile:v high -level 4.1 \
  -c:a aac -b:a 160k -ac 2 -ar 48000 \
  -movflags +faststart out.mp4
```

VAAPI включается переменной `KOKA_VAAPI_DEVICE=/dev/dri/renderD128`; при ошибке
ffmpeg автоматически повторяет transcode на libx264. Фильтр всегда ограничивает
выход 1920×1080 и 30 fps — независимо от исходника.

Ограничения: VP9 10-bit на HD 620 декодируется не всегда; при ошибке VAAPI — откат на libx264. Аудио всегда AAC-LC 48 кГц, stereo (5.1 допускается спецификацией, но для YouTube не требуется).

HLS-вариант (резерв):

```bash
ffmpeg -hide_banner -y -i in.mp4 -c copy \
  -f hls -hls_time 4 -hls_playlist_type vod \
  -hls_segment_type fmp4 -hls_fmp4_init_filename init.mp4 \
  -hls_segment_filename '%05d.m4s' index.m3u8
```

После генерации из плейлиста удаляется строка `#EXT-X-PLAYLIST-TYPE:VOD` (тег не поддерживается) и не добавляется `#EXT-X-INDEPENDENT-SEGMENTS`.

Минимальный плейлист, который обязан понять AVPlay 2017:

```
#EXTM3U
#EXT-X-VERSION:7
#EXT-X-TARGETDURATION:4
#EXT-X-MEDIA-SEQUENCE:0
#EXT-X-MAP:URI="init.mp4"
#EXTINF:4.00000,
00000.m4s
#EXTINF:4.00000,
00001.m4s
#EXT-X-ENDLIST
```

### 4.6 Кэш и диск

- Каталог: `/var/cache/koka/<video_id>/<height>.mp4` (временные файлы — `/var/cache/koka/.tmp/`).
- Лимит: 100 ГБ по умолчанию (настраивается). 1080p AVC ≈ 1,6 ГБ/ч, 720p ≈ 0,7 ГБ/ч.
- Вытеснение: LRU по `atime`, защита от вытеснения файла, который сейчас отдаётся (protect_key на время публикации; открытый fd переживает unlink).
- Метаданные и постеры: `data_dir/thumbs/`, постеры 320×180 JPEG.
- Постеры проксируются через hub (`/api/v1/thumb/{id}`): TV не ходит на i.ytimg.com напрямую — это снимает вопрос TLS-шифров и DNS.

### 4.7 API

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/v1/search?q=&limit=20` | поиск |
| GET | `/api/v1/trending` | главная (тренды) |
| GET | `/api/v1/videos/{id}` | метаданные, качества, дорожки, статус кэша |
| POST | `/api/v1/videos/{id}/prepare` | создать job (`{"quality":"1080"}`) |
| GET | `/api/v1/jobs/{job_id}` | статус, прогресс, ETA, ошибка |
| GET | `/media/{id}/{quality}.mp4` | медиа, Range/206 |
| GET | `/api/v1/thumb/{id}?w=320` | постер |
| PUT | `/api/v1/progress/{id}` | позиция просмотра |
| GET | `/api/v1/history?limit=50` | история |
| PUT/DELETE | `/api/v1/favorites/{id}` | избранное |
| GET | `/api/v1/health` | версия yt-dlp, ffmpeg, POT, диск |

Пример ответа `GET /api/v1/videos/{id}`:

```json
{
  "id": "dQw4w9WgXcQ",
  "title": "…",
  "channel": "…",
  "duration_ms": 213000,
  "published": "2009-10-25",
  "thumb": "/api/v1/thumb/dQw4w9WgXcQ?w=320",
  "qualities": [
    {"label": "1080p", "height": 1080, "fps": 30, "vcodec": "avc1", "ready": true},
    {"label": "720p",  "height": 720,  "fps": 30, "vcodec": "avc1", "ready": false}
  ],
  "audio": [{"lang": "und", "codec": "aac", "channels": 2}],
  "playback": {"state": "ready", "url": "/media/dQw4w9WgXcQ/1080.mp4"}
}
```

Пример `POST /prepare` → `200`:

```json
{"job_id": "6f1c…", "state": "queued", "quality": "1080"}
```

`GET /api/v1/jobs/{job_id}`:

```json
{"state": "downloading", "progress": 0.42, "eta_s": 18, "error": null}
```

Формат ошибок единый: `{"error": {"code": "E_AUTH", "message": "…", "retryable": true}}`.

### 4.8 Оценка производительности NUC7

NUC7 (Kaby Lake, 2 ядра/4 потока, HD 620/640): remux 1080p — сотни кадров/с, ограничение — диск и сеть. Transcode 1080p30 H.264 через VAAPI — реального времени с запасом; libx264 veryfast — примерно 1,5–2× реального времени на двух ядрах. Одновременно: 2 загрузки + 1 transcode. При 4K-источнике (не нужен) — только VAAPI.

Узкое место — не CPU, а скорость отдачи googlevideo и троттлинг YouTube. Поэтому `--concurrent-fragments 4` важнее, чем оптимизация ffmpeg; prewarm — следующий этап.

## 5. Клиент

### 5.1 Каркас

```
client/
  config.xml
  index.html
  css/app.css
  js/core.js        // namespace, XHR, утилиты, ES5-полифиллы
  js/focus.js       // пространственная навигация
  js/router.js      // экраны, стек, back
  js/api.js         // обёртки над /api/v1
  js/screens/*.js   // home, search, catalog, player, settings
  js/player.js      // AVPlay state machine
  icon.png
```

ES5-правила: `var`, функции, IIFE; никаких `let/const`, стрелок, шаблонных строк, классов, `Promise` без полифилла, `fetch`, `Object.assign`, `Array.from`. Сборка — простой concat + terser (ES5 output); бандлер не обязателен, но допустим при `target: es5`.

Полифиллы: `es6-promise` (2,5 КБ) только если нужен Promise; иначе — колбэки. `XHR` с таймаутом 30–45 с для поиска/метаданных, 2 ретрая на сетевые ошибки и 5xx, `abort()` при уходе с экрана.

### 5.2 Экраны и навигация

| Экран | Содержимое | Клавиши |
|---|---|---|
| Home | ряды: «Продолжить», «Тренды», «Избранное» | стрелки, OK |
| Search | поле ввода (экранная клавиатура Tizen), результаты | OK, Back |
| Catalog | канал/плейлист, сетка 6×4 | стрелки |
| Player | видео + OSD (пауза, seek, качество, звук) | OK, влево/вправо, Back |
| Settings | сервер, качество по умолчанию, очистка кэша | стрелки |

Роутер хранит стек экранов и `lastFocus` каждого экрана; Back (10009) возвращает фокус туда, откуда пришли.

### 5.3 Focus engine

Геометрия, а не DOM-порядок: кандидат выбирается по направлению и расстоянию, с приоритетом оси движения.

```js
var Focus = (function () {
  var items = [], current = null;

  function box(el) {
    var r = el.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height,
             cx: r.left + r.width / 2, cy: r.top + r.height / 2 };
  }

  function set(item) {
    if (current) current.el.className = current.el.className.replace(' focused', '');
    current = item;
    item.el.className += ' focused';
    item.el.scrollIntoView(false);
  }

  function move(dir) {
    if (!current) { if (items.length) set(items[0]); return; }
    var a = box(current.el), best = null, bestScore = Infinity;
    for (var i = 0; i < items.length; i++) {
      var it = items[i];
      if (it === current || it.disabled) continue;
      var b = box(it.el);
      var dx = b.cx - a.cx, dy = b.cy - a.cy;
      var primary, secondary;
      if (dir === 39)      { if (dx <= 1) continue;  primary = dx; secondary = Math.abs(dy); }
      else if (dir === 37) { if (dx >= -1) continue; primary = -dx; secondary = Math.abs(dy); }
      else if (dir === 40) { if (dy <= 1) continue;  primary = dy; secondary = Math.abs(dx); }
      else                 { if (dy >= -1) continue; primary = -dy; secondary = Math.abs(dx); }
      var score = primary + secondary * 2;
      if (score < bestScore) { bestScore = score; best = it; }
    }
    if (best) set(best);
  }

  return { register: function (el, onEnter) { items.push({ el: el, onEnter: onEnter }); },
           move: move, current: function () { return current; },
           activate: function () { if (current && current.onEnter) current.onEnter(); },
           reset: function () { items = []; current = null; } };
})();
```

Клавиши:

```js
document.addEventListener('keydown', function (e) {
  var k = e.keyCode;
  if (k >= 37 && k <= 40) { Focus.move(k); e.preventDefault(); }
  else if (k === 13) { Focus.activate(); e.preventDefault(); }
  else if (k === 10009) { Router.back(); e.preventDefault(); }
});
```

Медиа-клавиши пульта регистрируются отдельно: `tizen.tvinputdevice.registerKey('MediaPlayPause')`, `'MediaPlay'`, `'MediaPause'`, `'MediaStop'`, `'MediaRewind'`, `'MediaFastForward'`. Без регистрации эти коды не приходят в `keydown`.

### 5.4 AVPlay lifecycle

```js
var Player = (function () {
  var av = null, lastTick = 0, watchdog = null, retries = 0, url = null, pos = 0;

  function listener() {
    return {
      onbufferingstart: function () { UI.buffering(true); },
      onbufferingcomplete: function () { UI.buffering(false); },
      oncurrentplaytime: function (ms) { lastTick = Date.now(); pos = ms; UI.tick(ms); },
      onstreamcompleted: function () { av.stop(); UI.ended(); },
      onerror: function (type) { recover(type); },
      onevent: function () {},
      onsubtitlechange: function () {},
      ondrmevent: function () {}
    };
  }

  function open(u, startMs, onReady, onFail) {
    url = u; pos = startMs || 0;
    try { av.stop(); } catch (e) {}
    try { av.close(); } catch (e) {}
    av.open(url);                              // -> IDLE
    av.setListener(listener());
    av.setDisplayRect(0, 0, 1920, 1080);       // база всегда 1920x1080
    av.setDisplayMethod('PLAYER_DISPLAY_MODE_LETTER_BOX');
    // seekTo асинхронен: prepareAsync вызывается только из его callback
    if (pos > 0) {
      av.seekTo(pos, prepare, prepare);
    } else {
      prepare();
    }

    function prepare() {
      av.prepareAsync(function () { av.play(); onReady(); }, function (e) { onFail(e); });
    }
    startWatchdog();
  }

  function recover(type) {
    if (retries++ >= 3) { UI.fatal(type); return; }
    UI.recover();                               // «восстанавливаем…»
    setTimeout(function () { open(url, pos, UI.resumed, UI.fatal); }, 1000 * retries);
  }

  function startWatchdog() {
    if (watchdog) clearInterval(watchdog);
    lastTick = Date.now();
    watchdog = setInterval(function () {
      if (av.getState() === 'PLAYING' && Date.now() - lastTick > 15000) recover('stall');
    }, 5000);
  }

  return { init: function () { av = webapis.avplay; },
           open: open,
           pause: function () { if (av.getState() === 'PLAYING') av.pause(); },
           resume: function () { if (av.getState() === 'PAUSED') av.play(); },
           seek: function (ms) { av.seekTo(ms); },
           stop: function () { try { av.stop(); } catch (e) {} if (watchdog) clearInterval(watchdog); },
           position: function () { return pos; } };
})();
```

Порядок обязателен: `open` → `setListener` → `setDisplayRect` → `seekTo` (в IDLE) → **дождаться callback seekTo** → `prepareAsync` → `play`. `prepare()` синхронный и блокирует UI-поток — не использовать. `stop()` после `onstreamcompleted` обязателен, иначе остаётся последний кадр.

Треки:

```js
var tracks = webapis.avplay.getTotalTrackInfo();   // PLAYING/PAUSED после prepareAsync
for (var i = 0; i < tracks.length; i++) {
  if (tracks[i].type === 'AUDIO') { /* tracks[i].index, extra_info.language */ }
}
webapis.avplay.setSelectTrack('AUDIO', index);
```

Состояние READY для `getTotalTrackInfo()` документировано только при синхронном `prepare()`; при `prepareAsync()` список запрашивается после начала воспроизведения.

Для YouTube-ролика с одной дорожкой меню звука скрывается: показывать выбор из одного пункта — дефект UX.

### 5.5 Состояния и восстановление

| Событие | Действие |
|---|---|
| `onbufferingstart` | OSD «Буферизация», таймаут 20 с → recover |
| `onerror` | recover с сохранением позиции, до 3 попыток |
| нет `oncurrentplaytime` 15 с | stall → recover |
| `onstreamcompleted` | `stop()`, PUT progress, следующий ролик |
| выход из приложения | PUT progress, `stop()` |
| сеть пропала | recover; если сервер недоступен 3 раза — экран ошибки с «Повторить» |

Позиция хранится на сервере (источник истины) и дублируется в `localStorage` для мгновенного возобновления при старте.

### 5.6 Прогресс, история, избранное

- PUT `/api/v1/progress/{id}` каждые 10 с, при паузе и при выходе; тело: `{position_ms, duration_ms}`.
- Просмотрено: `position_ms / duration_ms > 0.95` или `duration_ms - position_ms < 15000`.
- История — серверная, 500 записей, LRU (prune при старте).
- Избранное — серверное, идемпотентный PUT/DELETE.
- «Продолжить» на главной — из истории, где 5% < прогресс < 95%.

### 5.7 Бюджеты UI

- DOM ≤ 1500 узлов на экран; ряды виртуализируются (6 рядов × 8 карточек).
- Постеры 320×180 JPEG, `img` с `onerror` → заглушка; не более 48 одновременных запросов.
- Анимации — только `opacity` и `transform`, 200 мс; без `box-shadow`-анимаций.
- Целевой FPS интерфейса — 30; на 2017 SoC 60 не реалистично.

## 6. Сборка, подпись, установка

`config.xml` (фрагмент):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<widget xmlns="http://www.w3.org/ns/widgets"
        xmlns:tizen="http://tizen.org/ns/widgets"
        id="http://koka.local/tv" version="1.0.0" viewmodes="maximized">
  <tizen:application id="Koka.Tv" package="Koka" required_version="3.0"/>
  <content src="index.html"/>
  <feature name="http://tizen.org/feature/network.internet"/>
  <tizen:privilege name="http://tizen.org/privilege/internet"/>
  <tizen:privilege name="http://tizen.org/privilege/tv.inputdevice"/>
  <tizen:profile name="tv"/>
  <tizen:setting screen-orientation="landscape" context-menu="disable"
                 background-support="disable" encryption="disable"/>
  <access origin="http://192.168.1.10:8080" subdomains="true"/>
</widget>
```

Подпись и установка:

```bash
sdb connect 192.168.1.189:26101
sdb devices                                  # ожидается UE49M5510
tizen package -t wgt -s koka-tv -- .buildResult
tizen install -n Koka.wgt -t UE49M5510 -- .
tizen run -p Koka.Tv -t UE49M5510
```

Требования: Developer Mode на TV включён, Host PC IP указывает на машину сборки, в Certificate Manager создан Samsung-профиль (author + distributor с DUID телевизора). Документированный Samsung путь установки — `tizen install`; `sdb install` на части прошивок ведёт себя иначе, поэтому в скриптах используется только `tizen install`.

DUID: `sdb -s 192.168.1.189:26101 shell 0 getduid` либо Settings → Support → About This TV → Device Unique ID.

## 7. Тестирование

### 7.1 Host-тесты сервера

- Юнит: выбор формата (таблица «входные форматы → ожидаемый селектор»), ключ кэша, LRU, парсер ошибок yt-dlp.
- Интеграция: локальный HTTP-сервер с фикстурой MP4; проверка Range (206, `Content-Range`, `Accept-Ranges`), HEAD, ETag.
- Контракт: `ffprobe` на выходе — `h264/high|main|baseline/level≤4.1/yuv420p`, ≤1920×1080, ≤60 fps, ≤20 Мбит/с, `aac/lc/44.1–48 кГц/≤2 канала`; файл без аудио не публикуется.
- Отказ: подмена yt-dlp на заглушку с 403 → ожидается `E_AUTH` и смена клиента.

### 7.2 Probe-приложение на TV (первый шаг, до основного кода)

Минимальный WGT, который логирует в `sdb dlog`:

1. `webapis.avplay.getVersion()`, `getCodecInfo()`; отсутствие AVPlay — FAIL.
2. `typeof Promise`, `typeof fetch`, `typeof Object.assign`, наличие `display:flex`, `gap`.
3. Все `keydown` с кодом (пульт: стрелки, OK, Back, Play/Pause, Rewind, FF) — в dlog строкой `PROBEKEY`.
4. Воспроизведение файлов с hub через документированный `<object type="application/avplayer">`: 1080p AVC с seek на 5 с, 720p AVC, HLS fMP4, файл с двумя аудиодорожками, VP9 video-only и VP9+Opus — фиксировать `onerror`, `onbufferingcomplete`, позицию, seek и `getTotalTrackInfo()`.
5. HTTPS-запрос к hub с TLS-профилем «только AES-256-GCM» — ожидается отказ (проверка строки таблицы).
6. Медиа-тесты не запускаются, пока не завершились асинхронные проверки health/TLS.

Без этих шести пунктов нельзя утверждать, что архитектура верна: они проверяют ровно те [H], от которых зависит выбор режима отдачи.

### 7.3 Матрица приёмочных испытаний

| ID | Проверка | Метод | Критерий |
|---|---|---|---|
| T1 | Установка WGT | `tizen install` | приложение запускается, иконка в меню |
| T2 | Холодный старт UI | секундомер/лог | ≤ 5 с до интерактивного экрана |
| T3 | Навигация | 200 нажатий подряд | фокус не теряется, нет «прыжков» |
| T4 | Поиск | запрос из 3 слов | ≤ 2 с из кэша, ≤ 6 с холодный |
| T5 | Подготовка 10-мин ролика | лог job | ≤ 25 с на 1080p |
| T6 | Старт playback | `onbufferingcomplete` | ≤ 3 с из кэша, ≤ 10 с холодный |
| T7 | Seek ±30 с | 20 раз | ≤ 1,5 с, без рассинхрона |
| T8 | Пауза/продолжение | 10 циклов | без потери позиции |
| T9 | Качество | переключение 1080↔720 | перезапуск с той же позиции ±2 с |
| T10 | Аудиодорожка | файл с 2 дорожками | переключение без потери позиции |
| T11 | Возобновление | выход и вход | позиция ±2 с |
| T12 | Обрыв сети | выключить Wi-Fi на 10 с | восстановление ≤ 5 с, позиция сохранена |
| T13 | Ошибка источника | удалённое видео | экран ошибки, без зависания |
| T14 | Длинный ролик | 2 ч | без OOM и деградации |
| T15 | Soak | 2 ч непрерывно | RSS TV не растёт, UI 30 fps |
| T16 | Кэш | 20 роликов | LRU вытесняет, диск не растёт выше лимита |
| T17 | Рестарт hub | kill -9 во время playback | клиент показывает ошибку и восстанавливается |
| T18 | TLS | HTTPS с AES-256-GCM | документированный отказ подтверждён |
| T19 | VP9 | прямой файл | отказ (подтверждение отсутствия кодека) |
| T20 | Пульт | все медиа-клавиши | коды приходят после `registerKey` |

### 7.4 Метрики и пороги

Собирать на сервере: время фаз job, скорость загрузки, доля transcode, попадания в кэш. На клиенте: время до первого кадра, число recover, число stall, длительность сессии.

Порог для перехода на HLS-режим (B): медиана холодного старта роликов > 20 мин превышает 15 с при трёх попытках. До этого B не реализуется.

## 8. Риски и гипотезы

| ID | Риск/гипотеза | Тип | Проверка | Смягчение |
|---|---|---|---|---|
| R1 | YouTube меняет извлечение, yt-dlp ломается | риск | ежедневный smoke-тест `/health` | автообновление yt-dlp, алерт |
| R2 | У части роликов нет AVC 1080p | риск | выборка 100 роликов | transcode VP9→H.264 |
| R3 | 403/PO-токен на GVS | риск | лог `E_AUTH` | bgutil, смена клиента, cookies |
| R4 | AVPlay не даёт seek в progressive MP4 без полной загрузки | [H] | T7 | faststart + полный файл в кэше |
| R5 | HLS fMP4 на 2017 ведёт себя как live без `PLAYLIST-TYPE` | [H] | T14 (B-режим) | не использовать B без подтверждения |
| R6 | HTTPS к hub не устанавливается из-за шифров | [S]/[H] | T18 | HTTP в LAN, TLS только с AES-128-GCM |
| R7 | VP9 отсутствует у 17TV_STANDARD | [S] | T19 | только AVC, transcode |
| R8 | Мульти-аудио у YouTube редко, меню пустое | риск | T10 | скрывать меню при одной дорожке |
| R9 | Подпись WGT/DUID | риск | T1 | Samsung-профиль, DUID |
| R10 | Производительность UI на 2017 SoC | [H] | T2, T15 | виртуализация, 30 fps |
| R11 | Юридические ограничения YouTube ToS | риск | — | LAN-only, без публикации |
| R12 | HLS-формат 96 исчезает (A/B) | риск | лог форматов | не полагаться, только fallback |

## 9. План этапов

| Этап | Содержание | Выход |
|---|---|---|
| M0 | Probe-WGT на TV: 6 пунктов раздела 7.2 | отчёт с логами, подтверждение/опровержение R4–R7, R10 |
| M1 | Hub: yt-dlp + POT + remux + кэш + API поиска/метаданных/медиа | T5, T6 на ПК-клиенте (curl/VLC) |
| M2 | Клиент: каркас, фокус, home/search/catalog, плеер | T1–T4, T7–T9 |
| M3 | История, прогресс, избранное, восстановление | T11–T13, T17 |
| M4 | Выбор качества/звука, HLS-режим по результату T6/T14 | T9, T10, T14 |
| M5 | Soak, метрики, очистка кэша, документация эксплуатации | T15, T16, T20 |

M0 выполняется первым и может отменить часть M4: если AVPlay ведёт себя иначе, чем описано, меняется режим отдачи, а не весь проект.

## 10. Источники

Samsung Developer:

- 2017 TV Video Specifications — https://developer.samsung.com/smarttv/develop/specifications/media-specifications/2017-tv-video-specifications.html
- General Specifications (Streaming Feature Support, HLS Tag Support, MSE/EME) — https://developer.samsung.com/smarttv/develop/specifications/general-specifications.html
- Web Engine Specifications — https://developer.samsung.com/smarttv/develop/specifications/web-engine-specifications.html
- AVPlay API — https://developer.samsung.com/smarttv/develop/api-references/samsung-product-api-references/avplay-api.html
- Playback Using AVPlay — https://developer.samsung.com/smarttv/develop/guides/multimedia/media-playback/using-avplay.html
- Adaptive Streaming — https://developer.samsung.com/smarttv/develop/guides/multimedia/adaptive-streaming.html
- Creating Certificates — https://developer.samsung.com/smarttv/develop/getting-started/setting-up-sdk/creating-certificates.html
- Command Line Interface — https://developer.samsung.com/smarttv/develop/getting-started/using-sdk/command-line-interface.html

yt-dlp / медиа:

- PO Token Guide — https://github.com/yt-dlp/yt-dlp/wiki/Po-Token-Guide
- bgutil-ytdlp-pot-provider — https://github.com/Brainicism/bgutil-ytdlp-pot-provider
- yt-dlp format selection — https://github.com/yt-dlp/yt-dlp#format-selection

Donor-проекты:

- JellyLean (ES5, AVPlay, Tizen 3.0, UE43M5602) — https://github.com/MaCHeaMaRoBi/JellyLean
- jellyfin-tizen (AVPlay-обёртка, ограничения HTML-плеера) — https://github.com/jellyfin/jellyfin-tizen
- TizenTube (Tizen 3.0+, сборка под M47) — https://github.com/reisxd/TizenTube

Веб-платформа:

- Chromium M47 = Chrome 47; Grid — 57, flex `gap` — 84, custom properties — 49 (caniuse/MDN).
