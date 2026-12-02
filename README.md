# Пиздаблятор 2.0 — стебёт кента через OpenRouter

Телеграм-бот, который выбирает "кента" в чате и отвечает подколом на каждое его
сообщение. Ответы генерирует модель через OpenRouter — ID модели задаётся
прямо в чате командой бота.

## Установка и запуск

1. Клонируйте репозиторий:
```bash
git clone https://github.com/NTAR777/pizdablyator
```

```bash
cd pizdablyator
```

```bash
pip install -r requirements.txt
```

2. Создайте файл `.env` со следующим содержимым:
```env
BOT_TOKEN=токен_от_BotFather
OPENROUTER_API_KEY=sk-or-v1-...клю4_из_https://openrouter.ai/keys
# Опционально: прокси, если Telegram/OpenRouter недоступны напрямую.
# 10808 — обычно SOCKS5 у v2rayN/xray, 10809 — HTTP:
PROXY_URL=socks5://127.0.0.1:10808
# Опционально: LOG_LEVEL=DEBUG — показывать в консоли даже игнорируемые сообщения
```

3. Запуск:
```bash
python bot.py
```

## Команды бота (прямо в чате)

| Команда | Что делает |
|---|---|
| `/target <user_id>` или реплай `/target` | Выбрать кента **глобально — для всех чатов** |
| `/target here <user_id>` или реплай `/target here` | Кент только для текущего чата |
| `/target off` | Снять глобальную цель |
| `/target here off` | Убрать локальную цель чата (дальше действует глобальная) |
| `/model <id>` | Модель OpenRouter (глобально), например `deepseek/deepseek-chat-v3.1:free` |
| `/prompt <текст>` / `/prompt reset` | Стиль стёба (системный промт) |
| `/status` | Настройки текущего чата (в консоль) |

ID моделей смотрите на https://openrouter.ai/models (для бесплатных берите
варианты с пометкой `:free`).

## Как узнать user_id кента

Проще всего: реплай на его сообщение командой `/target` — бот сам вытащит ID.
Либо попросите кента написать боту @userinfobot.

Настройки хранятся в `config.json`: глобальный блок `global` + локальные
оверрайды чатов. При миграции группы в супергруппу (смена chat_id) настройки
переносятся автоматически.

## Запуск в Docker (бот + прокси в контейнерах)

Архитектура: контейнер `proxy` (sing-box) с локальным SOCKS/HTTP на `127.0.0.1:2080`
и контейнер `bot`, подключённый к его сети (`network_mode: service:proxy`) —
поэтому в `.env` работает та же строка `PROXY_URL=socks5://127.0.0.1:2080`.

1. Положи конфиг прокси в `sing-box/config.json` (шаблон с заглушками —
   `sing-box/config.example.json`). Из экспорта Throne/Nekoray нужен блок
   `outbounds` с узлом; TUN-режим и `dns-in` в контейнере не нужны и выпилены.
2. `.env` (рядом с compose): `BOT_TOKEN`, `OPENROUTER_API_KEY`,
   `PROXY_URL=socks5://127.0.0.1:2080`. В образ токены не попадают —
   `.dockerignore` режет `.env`, оно подхватывается через `env_file`.
3. Старт: `docker compose up -d --build`
4. Логи: `docker compose logs -f bot` (или `logs -f proxy`)
5. Стоп: `docker compose down`

Настройки кента хранятся в `data/config.json` — папка `data/` монтируется в
контейнер, настройки переживают пересоздание контейнеров.

## Если linux arch или просто хотим окружение
1. Создаём окружение
```bash
python -m venv venv
```
2. Запускаем окружение:

Для Windows
```bash
venv\Scripts\activate
```
Для Linux/MacOS
```bash
source venv/bin/activate
```
3. Устанавливаем зависимости в окружение:
```bash
pip install -r requirements.txt
```
Для выхода из окружения:
```bash
deactivate
```
