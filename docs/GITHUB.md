# Публикация на GitHub

Репозиторий уже инициализирован локально (`git init`, первый коммит).
Нужно только создать пустой репозиторий на GitHub и отправить туда `main`.

## 1. Создать репозиторий

https://github.com/new

- имя: `koka-tv`;
- **без** README, .gitignore и лицензии (они уже есть);
- видимость: private, если не хотите публиковать сразу.

## 2. Отправить

```bash
cd /root/TizenTV

# SSH (рекомендуется)
git remote add origin git@github.com:<user>/koka-tv.git

# или HTTPS
# git remote add origin https://github.com/<user>/koka-tv.git

git branch -M main
git push -u origin main
```

Проверка SSH:

```bash
ssh -T git@github.com
```

Если ключа нет:

```bash
ssh-keygen -t ed25519 -C "koka-tv"
cat ~/.ssh/id_ed25519.pub
# добавить вывод в https://github.com/settings/keys
```

Для HTTPS нужен personal access token (scope `repo`), пароль GitHub
не подходит.

Скрипт-обёртка:

```bash
scripts/publish_github.sh git@github.com:<user>/koka-tv.git
```

## 3. Если на этой машине нет доступа к GitHub

Создать bundle и перенести файлом:

```bash
scripts/make_bundle.sh
# koka-tv.bundle появится рядом с каталогом проекта
```

На машине с доступом:

```bash
git clone koka-tv.bundle koka-tv
cd koka-tv
git remote set-url origin git@github.com:<user>/koka-tv.git
git push -u origin main
```

## 4. Что не должно попасть в репозиторий

`.gitignore` уже исключает:

- `.dev/`, `dist/`, `*.wgt`;
- сгенерированные `server/fixtures/*.mp4|webm`;
- `.venv/`, `__pycache__/`;
- сертификаты и токены (их здесь нет, и они не должны появиться).

Проверка перед push:

```bash
git status --short
git ls-files | grep -Ei 'p12|pem|key|cookie' || true
```

## 5. Теги и релизы

```bash
git tag -a v0.1.0 -m "M1: hub + client skeleton"
git push origin v0.1.0
```

WGT в релиз не прикладывается: он подписан под DUID конкретного телевизора
и на другом устройстве не установится. Собирайте из исходников.
