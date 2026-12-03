# API хаба

Базовый URL: `http://<nuc-ip>:8080`. Формат — JSON, UTF-8.
Ошибки: `{"error": {"code": "...", "message": "...", "retryable": true|false}}`.

## Эндпоинты

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/v1/health` | версии, POT, готовность источника, кэш, диск |
| GET | `/api/v1/search?q=&limit=` | поиск (limit 1..30) |
| GET | `/api/v1/trending?limit=` | тренды (может быть пусто) |
| GET | `/api/v1/videos/{id}` | метаданные, качества, прогресс, избранное |
| GET | `/api/v1/videos/{id}/related` | похожие видео (mix; может быть пусто) |
| GET | `/api/v1/channels/{id}?limit=` | последние видео канала |
| GET | `/api/v1/playlists/{id}?limit=` | элементы плейлиста |
| GET | `/api/v1/suggest?q=` | поисковые подсказки (может быть пусто) |
| GET | `/api/v1/subtitles/{id}?lang=` | URL WebVTT-субтитров |
| GET | `/api/v1/sponsor/{id}` | сегменты SponsorBlock |
| GET/PUT | `/api/v1/settings` | простые настройки `key -> value` |
| POST | `/api/v1/videos/{id}/prepare` | создать job |
| GET | `/api/v1/jobs/{job_id}` | состояние job |
| GET | `/api/v1/jobs/{job_id}/events` | SSE прогресса |
| DELETE | `/api/v1/jobs/{job_id}` | отменить активный job |
| GET/HEAD | `/media/{id}/{quality}.mp4` | медиа, Range/206 |
| GET/HEAD | `/media/subs/{id}/{lang}.vtt` | WebVTT-файл |
| GET | `/api/v1/thumb/{id}?w=320` | постер 320×180 JPEG |
| PUT | `/api/v1/progress/{id}` | сохранить позицию |
| GET | `/api/v1/history?limit=` | история |
| GET | `/api/v1/favorites` | избранное |
| PUT/DELETE | `/api/v1/favorites/{id}` | добавить/убрать |

## Примеры

`GET /api/v1/videos/dQw4w9WgXcQ`:

```json
{
  "id": "dQw4w9WgXcQ",
  "title": "…",
  "channel": "…",
  "duration_ms": 213000,
  "published": "2009-10-25",
  "thumb": "/api/v1/thumb/dQw4w9WgXcQ",
  "qualities": [
    {"label": "1080p", "height": 1080, "fps": 30, "vcodec": "avc1",
     "transcode": false, "ready": true},
    {"label": "720p", "height": 720, "fps": 30, "vcodec": "avc1",
     "transcode": false, "ready": false}
  ],
  "playback": {"state": "ready", "url": "/media/dQw4w9WgXcQ/1080.mp4"},
  "progress": {"video_id": "dQw4w9WgXcQ", "position_ms": 42000,
               "duration_ms": 213000, "updated_at": 1790000000},
  "favorite": false
}
```

`POST /api/v1/videos/{id}/prepare`:

```json
{"quality": "1080"}
```

Ответ `200`:

```json
{"job_id": "6f1c2a9b0d31", "state": "queued", "quality": "1080"}
```

Если файл уже в кэше:

```json
{"job_id": "cached-720", "state": "ready", "quality": "720",
 "url": "/media/dQw4w9WgXcQ/720.mp4"}
```

Важно: `quality` в ответе и в URL — фактически произведённая высота, а не
запрошенная. Если для 1080p нет формата, сервер отдаст 720p и клиент увидит
это в `quality`/`url`.

`GET /api/v1/jobs/{job_id}`:

```json
{"id": "6f1c2a9b0d31", "video_id": "dQw4w9WgXcQ", "quality": "1080",
 "state": "downloading", "progress": 0.42, "eta_s": null, "error": null,
 "url": null}
```

Абсолютный путь к файлу в ответе не публикуется.

Состояния: `queued`, `resolving`, `downloading`, `muxing`, `verifying`, `ready`, `failed`.

Коды ошибок: `E_SOURCE`, `E_AUTH`, `E_NO_FORMAT`, `E_DL`, `E_MUX`, `E_PROBE`,
`E_TRANSCODE`, `E_DISK`, `E_TIMEOUT`, `E_INTERNAL`, `E_NOT_READY`, `E_QUALITY`,
`E_BUSY`, `E_MISSING`, `E_NO_YTDLP`, `E_REQUEST`, `E_NO_SUB`, `E_LANG`,
`E_SETTING`.

Если задан `KOKA_API_TOKEN`, все `/api/v1/*`, кроме `/api/v1/health`, требуют
заголовок `X-Koka-Token` или `?token=` (для SSE). Медиа и субтитры не требуют
токена: `<object type="application/avplayer">` не умеет отправлять заголовки,
поэтому хаб должен быть доступен только в LAN.

`GET /api/v1/channels/{id}` и `/api/v1/playlists/{id}` возвращают
`{"id": "...", "items": [...]}`; `related` — `{"items": [...]}`. Если YouTube
не отдал mix/канал, список пустой, а не `502`.

`GET /api/v1/subtitles/{id}?lang=ru` возвращает:

```json
{"lang": "ru", "url": "/media/subs/dQw4w9WgXcQ/ru.vtt"}
```

`GET /api/v1/sponsor/{id}`:

```json
{"items": [{"category": "sponsor", "start_ms": 12000, "end_ms": 45000}]}
```

Ошибки SponsorBlock не ломают playback: возвращается пустой список или
устаревший кэш.

`GET /api/v1/jobs/{id}/events` — SSE; при `ready`/`failed` поток закрывается.
Клиент может продолжать polling `GET /jobs/{id}`.

`DELETE /api/v1/jobs/{id}` отменяет только активный job; для завершённого —
`409 E_NO_JOB`.

`PUT /api/v1/progress/{id}`:

```json
{"position_ms": 42000, "duration_ms": 213000}
```

Пара `(0, 0)` игнорируется: ранний Back до начала воспроизведения не стирает
сохранённую позицию. Для сброса нужно явно передать ненулевую позицию/длительность.

`GET /api/v1/health` дополнительно возвращает `ready` и `source_error`:
`ready=false` означает, что источник (yt-dlp) не готов, хотя процесс жив.

`GET /api/v1/history`:

```json
{"items": [
  {"id": "…", "title": "…", "channel": "…", "thumb": "/api/v1/thumb/…",
   "position_ms": 42000, "duration_ms": 213000, "fraction": 0.197,
   "updated_at": 1790000000}
]}
```

## Медиа

`GET /media/{id}/{quality}.mp4` отдаёт файл через `FileResponse` с поддержкой
Range. Ожидаемые заголовки:

```
HTTP/1.1 206 Partial Content
Accept-Ranges: bytes
Content-Range: bytes 0-99/3456925
Content-Length: 100
Content-Type: video/mp4
```

Если job не готов — `404` с `E_NOT_READY`. Клиент должен сначала вызвать
`prepare` и дождаться `state=ready`.
