# Changelog

## 0.1.1 — 2026-12-03

Исправления по итогам аудита M1 (read-only review + host tests).

- `server/`: атомарный single-flight `prepare`, восстановление осиротевших jobs
  при старте, реальный `job_timeout_s`, лимит `KOKA_MAX_JOBS`, workdir внутри
  ФС кэша + fsync + fallback копирования при EXDEV; evict защищает активный
  ключ и удаляет строки индекса; `ready` только после проверки файла;
  ETag стабилен (atime без mtime); `(0,0)` прогресса игнорируется; favorites
  валидируются; health различает liveness/readiness; постеры ограничены по
  размеру/параллелизму/негативному кэшу; VAAPI включается и откатывается на
  x264; verify проверяет Level 4.1, профиль, 1080p, fps, битрейт и AAC-LC.
- `client/`: `Router.replace` для retry, сохранение focus/params, поколения
  экрана и отмена XHR, guard прогресса, seek через callback, сброс retry после
  стабильного воспроизведения, фактические quality в меню, медиа-клавиши,
  очередь постеров, обрезка карточек.
- `probe/`: FAIL при отсутствии AVPlay, отдельные VP9-only и VP9+Opus,
  `<object application/avplayer>`, seek, две аудиодорожки, `PROBEKEY`,
  блокировка медиа-тестов на время health/TLS.
- `scripts/`, `docs/`, тесты: 48 host-тестов, новые фикстуры.

## 0.1.0 — 2026-12-01

Первый рабочий скелет (M1).

- `server/`: FastAPI-хаб, yt-dlp с цепочкой клиентов и PO-токенами,
  remux в faststart MP4, VAAPI/x264 transcode, SQLite (история, прогресс,
  избранное, jobs), LRU-кэш, Range-раздача, health, thumbnails.
- `client/`: WGT для Tizen 3.0 на ES5, пространственная D-pad навигация,
  экранная клавиатура, каталог/поиск/плеер/настройки, AVPlay с recovery
  и сохранением позиции.
- `probe/`: M0 probe-WGT — версия AVPlay, кодеки, ES5-факты, CSS, коды
  пульта, MP4/HLS/VP9, TLS, health хаба.
- `docs/`: установка хаба и TV, M0, испытания, API, GitHub.
- `scripts/`: фикстуры, иконки, сборка/установка WGT, bundle, публикация.
- 17 host-тестов: селектор форматов, кэш, API, Range, прогресс, избранное.
