# Changelog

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
