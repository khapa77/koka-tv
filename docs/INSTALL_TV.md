# Установка клиента на телевизор

Телевизор: Samsung UE49M5510, Tizen 3.0, модельная группа 17TV_STANDARD (FHD).
Приложение ставится как подписанный WGT; на самом TV ничего дополнительно
устанавливать не нужно.

## 1. Tizen Studio

Нужен Tizen Studio с TV-расширением и Web CLI. Проверенные версии — 5.x/6.x;
CLI должен уметь `tizen package -t wgt`.

```bash
tizen version
tizen package --help
sdb version
```

## 2. Developer Mode на TV

1. На пульте: `Apps` → набрать `12345` → `Developer mode` → `On`.
2. `Host PC IP` — IP машины, с которой собираете и ставите (не хаба).
3. Перезагрузить TV (выключить/включить питание).
4. Проверить: `sdb connect 192.168.1.189:26101`, затем `sdb devices` —
   в списке должен быть `UE49M5510`.

## 3. Сертификат

В Tizen Studio: `Tools → Certificate Manager → + → Samsung → TV`.

- Author certificate — создать новый (нужен Samsung-аккаунт).
- Distributor certificate — добавить DUID телевизора.

DUID:

```bash
sdb -s 192.168.1.189:26101 shell 0 getduid
```

или на TV: `Settings → Support → About This TV → Device Unique ID`.

Профиль назовите `koka` — скрипты используют его по умолчанию
(`TIZEN_PROFILE`).

## 4. Адрес хаба

Перед сборкой:

```bash
$EDITOR client/js/config.js     # KokaConfig.hub = 'http://<nuc-ip>:8080'
$EDITOR probe/js/config.js      # ProbeConfig.hub — для M0
```

Адрес можно поменять и на телевизоре: `Настройки → Сервер`.

## 5. Сборка и установка

```bash
scripts/gen_icons.sh
scripts/build_client.sh          # dist/Koka.wgt
TV_IP=192.168.1.189 TV_TARGET=UE49M5510 scripts/install_tv.sh
```

`build_client.sh` вызывает `tizen package -t wgt -s koka -- client`.
Если CLI не принимает каталог напрямую, соберите в Tizen Studio:
`File → Open Project → client`, затем `Project → Build` и
`Project → Build Signed Package`.

## 6. Логи

```bash
sdb dlog | grep -E 'Koka|avplay|JavaScript'
```

Полезные сообщения:

- `AVPlay is not available (missing $WEBAPIS/webapis/webapis.js)` — в
  `index.html` нет подключения `$WEBAPIS/webapis/webapis.js`.
- `no screen ...` — опечатка в `Koka.Router.add`.
- `E_NOT_READY` в ответе — клиент открыл `/media/...` до завершения job.

## 7. Диагностика

| Симптом | Причина | Действие |
|---|---|---|
| `install` отклонён | нет DUID в distributor | пересоздать сертификат |
| Приложение не появляется | неверный `package`/`id` | сверить `config.xml` |
| Чёрный экран | нет `$WEBAPIS/webapis/webapis.js` | добавить script |
| Видео не начинается | AVPlay не открыл URL | `sdb dlog`, проверить `curl` с ПК |
| Звук есть, картинки нет | `setDisplayRect`/прозрачность | см. `player.js` |
| Пульт не реагирует | `registerKey` не вызван | `app.js` |
| «Хаб недоступен» | IP/TV в другой сети | `Настройки → Сервер` |

## 8. Удаление

С главного экрана TV: удерживать `OK` на иконке → `Удалить`.
