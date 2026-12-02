# API хаба

Базовый URL: `http://<nuc-ip>:8080`. Формат — JSON, UTF-8.
Ошибки: `{"error": {"code": "...", "message": "...", "retryable": true|false}}`.

## Эндпоинты

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/v1/health` | версии, POT, кэш, диск |
| GET | `/api/v1/search?q=&limit=` | поиск (limit 1..30) |
| GET | `/api/v1/trending?limit=` | тренды (может быть пусто) |
| GET | `/api/v1/videos/{id}` | метаданные, качества, прогресс, избранное |
| POST | `/api/v1/videos/{id}/prepare` | создать job |
| GET | `/api/v1/jobs/{job_id}` | состояние job |
| GET/HEAD | `/media/{id}/{quality}.mp4` | медиа, Range/206 |
| GET | `/api/v1/thumb/{id}` | постер 320×180 JPEG |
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
{"job_id": "cached-1080", "state": "ready",
 "url": "/media/dQw4w9WgXcQ/1080.mp4"}
```

`GET /api/v1/jobs/{job_id}`:

```json
{"id": "6f1c2a9b0d31", "video_id": "dQw4w9WgXcQ", "quality": "1080",
 "state": "downloading", "progress": 0.42, "eta_s": null, "error": null,
 "path": null, "url": null}
```

Состояния: `queued`, `resolving`, `downloading`, `verifying`, `ready`, `failed`.

Коды ошибок: `E_SOURCE`, `E_AUTH`, `E_NO_FORMAT`, `E_DL`, `E_MUX`, `E_PROBE`,
`E_TRANSCODE`, `E_DISK`, `E_TIMEOUT`, `E_INTERNAL`, `E_NOT_READY`, `E_QUALITY`.

`PUT /api/v1/progress/{id}`:

```json
{"position_ms": 42000, "duration_ms": 213000}
```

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
