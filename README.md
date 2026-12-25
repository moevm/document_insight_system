# Document Insight System

## Запуск

Нужны Linux или Ubuntu в WSL2, Docker Engine с Compose v2, GNU Make, Python 3 и Git.

В корне проекта выполните:

```bash
cp .env_example .env
python3 -c "import secrets; print(secrets.token_hex(32))"
```

В `.env` укажите полученный ключ в `REVIEW_SERVICE_KEY`, задайте пароль `ADMIN_PASSWORD` и замените примерные значения секретов.

```bash
make build-all
make full-up-d
```

Откройте [localhost:8080](http://localhost:8080) и войдите как `admin` с паролем из `ADMIN_PASSWORD`. Если изменили `WEB_PORT`, используйте свой порт.

Для остановки выполните `make down`.

## Обновление существующего развёртывания

Добавьте `REVIEW_SERVICE_KEY` в существующий `.env` и повторите сборку и запуск.
