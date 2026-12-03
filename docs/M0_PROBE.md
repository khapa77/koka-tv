# M0: probe-WGT на телевизоре

Цель — до основного кода проверить шесть утверждений, от которых зависит
архитектура. Пока они не проверены, поведение TV в `ARCHITECTURE.md` помечено
`[H]` (гипотеза).

## 1. Подготовка

На NUC7/машине с хабом:

```bash
make fixtures          # sample_1080/720, sample_vp9_video, sample_vp9, sample_two_audio, sample_hls/
make dev               # KOKA_FIXTURES_DIR включает /fixtures, source=stub
curl -s http://127.0.0.1:8080/api/v1/health
```

В `probe/js/config.js` указать `hub` — IP машины с хабом, доступный с TV.

```bash
scripts/build_probe.sh
TV_IP=192.168.1.189 TV_TARGET=UE49M5510 scripts/install_probe.sh
```

## 2. Что нажать

Приложение запускается сразу и делает синхронные проверки. Список — под
заголовком; `↑/↓` — выбор, `OK` — запустить выбранный пункт.

1. Просмотреть строки: AVPlay version, Promise, fetch, Object.assign,
   localStorage, CSS grid/flex/gap, Hub health.
2. Спуститься к строкам `▶` и по очереди нажать OK:
   - MP4 1080p AVC — PASS требует буферизации, позиции ≥3 с и успешного
     seek на 5 с (callback `seekTo`);
   - MP4 720p AVC — PASS;
   - HLS fMP4 — PASS (если FAIL, режим B закрыт);
   - Two audio tracks — PASS, если `getTotalTrackInfo()` вернул ≥2 AUDIO;
   - VP9 video only — ожидается ошибка: чистый тест кодека без Opus;
   - VP9 + Opus — ожидается ошибка; сравнение с предыдущим пунктом отделяет
     проблему контейнера/аудио.
3. Нажимать клавиши пульта (стрелки, OK, Back, Play/Pause, Rewind, FF) —
   внизу экрана появится последний `keydown`, а в dlog — строка `PROBEKEY`.
   Медиа-тесты не запускаются, пока не завершились асинхронные проверки
   (health/TLS): индикатор `pending` внизу.

## 3. Как снять лог

```bash
sdb dlog | grep -E 'PROBE|Koka|avplay'
```

Каждая проверка печатает JSON:

```
PROBE {"ts":...,"results":[{"name":"AVPlay version","status":"PASS","detail":"1.0"},...]}
```

Сохраните лог в `docs/M0_RESULTS.md` (создайте файл) и приложите к задаче.

## 4. Ожидаемые результаты

| Проверка | Ожидание | Если иначе |
|---|---|---|
| AVPlay version | строка версии (не ошибка) | `$WEBAPIS` не подключён |
| Promise / fetch / Object.assign | PASS | собрать ES5-полифиллы |
| CSS grid | PASS (значит, **не поддерживается**) | проверить вёрстку |
| CSS flex | PASS | переписать layout на absolute |
| CSS flex gap | PASS (значит, **не поддерживается**) | заменить на margin |
| MP4 1080p | PASS | смотреть `curl -v` и `Range` на хабе |
| MP4 720p | PASS | проверить кодек/контейнер |
| HLS fMP4 | PASS | оставить только progressive MP4 |
| Two audio tracks | PASS | иначе меню звука скрывается |
| VP9 video only | PASS (значит, **ошибка воспроизведения**) | пересмотреть таблицу кодеков |
| VP9 + Opus | PASS (значит, **ошибка воспроизведения**) | отделить контейнер от Opus |
| Hub health | PASS | проверить IP и firewall |
| TLS | SKIP, пока не задан `ProbeConfig.https` | для отказа задать `httpsExpectFail=true` |

Важно: в probe `PASS` означает «результат совпал с ожиданием», а не
«функция поддерживается». Для CSS grid и VP9 ожидается отрицательный
результат. Версия AVPlay при исключении теперь даёт FAIL, а не PASS.

Probe создаёт документированный `<object type="application/avplayer">`;
PASS по видео подтверждает продвижение позиции и seek, но не заменяет
визуальную проверку картинки на телевизоре.

## 5. Что делать по результатам

- MP4 1080p играет, HLS нет → оставляем прогрессивный MP4 (основной режим).
- MP4 не играет, HLS играет → проверить `Content-Length`/`Range`; если Range
  не поддерживается, переходить на HLS fMP4.
- VP9 играет → таблица 17TV_STANDARD неполна; можно добавить VP9-путь, но
  только после повторной проверки на нескольких файлах.
- `Promise`/`fetch` отсутствуют → оставить только XHR и колбэки.
- Медиа-клавиши не приходят → проверить `registerKey` и `hwkey-event`.

## 6. Почему это отдельный WGT

Probe не зависит от клиента и хаба (кроме URL фикстур). Если основной клиент
не запустится из-за подписи или синтаксиса, probe всё равно покажет, что
умеет телевизор. Это единственный способ получить измерения, а не догадки.
