#!/usr/bin/env python3
"""
Пиздаблятор 2.0 — стебёт кента через OpenRouter.

Каждое сообщение кента уходит в модель, а бот отвечает подколом.
Модель и цель выбираются прямо в чате командами:
  /target <user_id>  (или реплаем на его сообщение: /target)
  /model <id>        (например: /model deepseek/deepseek-chat-v3.1:free)
  /prompt <текст>    (своё поведение бота, опционально)
  /status            (посмотреть текущие настройки)

Настройки хранятся в config.json и переживают перезапуск.
"""

import json
import logging
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from telegram.constants import ChatAction
from telegram.error import NetworkError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

load_dotenv()

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=LOG_LEVEL,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("pizdablyator")

# ================= НАСТРОЙКИ =================
BOT_TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TOKEN")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

# Прокси, если Telegram/OpenRouter недоступны напрямую.
# Пример: socks5://127.0.0.1:10808 (порт SOCKS5 у v2rayN/xray) или http://127.0.0.1:10809
# Пусто = работать напрямую, без прокси.
PROXY_URL = os.getenv("PROXY_URL")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
CONFIG_FILE = Path("config.json")

# Модель по умолчанию (бесплатная), меняется через /model
DEFAULT_MODEL = "deepseek/deepseek-chat-v3.1:free"

# Промт по умолчанию, меняется через /prompt
DEFAULT_PROMPT = (
    "Ты — Пиздаблятор, злой кореш из телеграм-чата. Твоя работа — стебать "
    "над каждым сообщением: короткий едкий подкол, 1-2 предложения, можно "
    "с матом. Не помогай и не отвечай по делу — только рофли над человеком "
    "и его сообщением. Пиши как обычное сообщение в телеге, без Markdown."
)


# ================= КОНФИГ =================
def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            logger.warning("config.json не читается (%s), начинаю с нуля", e)
    return {}


def save_config(cfg: dict) -> None:
    CONFIG_FILE.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def get_chat_cfg(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> dict:
    """Настройки конкретного чата с дефолтами."""
    store = context.bot_data.setdefault("config", load_config())
    entry = store.setdefault(str(chat_id), {})
    entry.setdefault("target_id", None)
    entry.setdefault("model", DEFAULT_MODEL)
    entry.setdefault("prompt", DEFAULT_PROMPT)
    return entry


def persist(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    save_config(context.bot_data["config"])
    logger.info("💾 Настройки сохранены (чат %s)", chat_id)


# ================= OPENROUTER =================
async def ask_openrouter(model: str, prompt: str, user_name: str, text: str) -> str:
    """Шлёт сообщение кента в OpenRouter и возвращает ответ модели."""
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"{user_name} пишет: {text}"},
        ],
        "max_tokens": 300,
        "temperature": 1.0,
    }
    async with httpx.AsyncClient(timeout=60, proxy=PROXY_URL or None) as client:
        response = await client.post(OPENROUTER_URL, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        return content.strip() if content else "Модель ответила пустотой, как и этот кент."


def error_hint(status_code: int) -> str:
    return {
        401: "Ключ OpenRouter неверный — проверь OPENROUTER_API_KEY в .env",
        402: "На аккаунте OpenRouter кончились кредиты",
        404: f"Модель не найдена — возьми правильный ID на https://openrouter.ai/models",
        429: "Лимит запросов OpenRouter, подожди чуть-чуть",
    }.get(status_code, f"OpenRouter вернул ошибку {status_code}")


async def on_error(update, context):
    """Ловим необработанные ошибки — чтобы бот не падал молча."""
    logger.error("Ошибка обработки апдейта: %s", context.error, exc_info=context.error)


async def delete_command(update) -> None:
    """Стирает команду из чата, чтобы кент ничего не увидел."""
    try:
        await update.effective_message.delete()
    except Exception as e:
        logger.warning(
            "⚠️ Не смог удалить команду: %s (в группах боту нужны права админа)", e
        )


# ================= КОМАНДЫ =================
async def cmd_model(update, context):
    """Задаёт модель OpenRouter: /model <id>. Молча: команда стирается из чата."""
    await delete_command(update)
    cfg = get_chat_cfg(context, update.effective_chat.id)
    if not context.args:
        logger.info(
            "🧠 Текущая модель: %s (чат %s). Задать: /model <id>",
            cfg["model"], update.effective_chat.id,
        )
        return
    cfg["model"] = context.args[0].strip()
    persist(context, update.effective_chat.id)
    logger.info("🧠 Модель изменена на %s", cfg["model"])


async def cmd_target(update, context):
    """Выбирает кента: /target <user_id> или реплаем на его сообщение. Молча."""
    await delete_command(update)
    cfg = get_chat_cfg(context, update.effective_chat.id)
    reply = update.effective_message.reply_to_message

    if not context.args:
        if cfg["target_id"]:
            logger.info(
                "🎯 Текущая цель: id %s (чат %s). Снять: /target off",
                cfg["target_id"], update.effective_chat.id,
            )
        else:
            logger.info(
                "🎯 Цель не выбрана (чат %s). Реплай на сообщение кента: /target",
                update.effective_chat.id,
            )
        return

    arg = context.args[0].lower()
    if arg in ("off", "выкл", "стоп"):
        cfg["target_id"] = None
        persist(context, update.effective_chat.id)
        logger.info("🎯 Цель снята (чат %s)", update.effective_chat.id)
        return

    if reply and reply.from_user and not reply.from_user.is_bot:
        cfg["target_id"] = reply.from_user.id
    elif arg.isdigit():
        cfg["target_id"] = int(arg)
    else:
        logger.info(
            "⚠️ /target: не понял аргумент %r — нужен реплай на сообщение или user_id", arg
        )
        return

    persist(context, update.effective_chat.id)
    logger.info(
        "🎯 Цель: id %s (чат %s) — подколы включены",
        cfg["target_id"], update.effective_chat.id,
    )


async def cmd_prompt(update, context):
    """Меняет промт бота: /prompt <текст>, сброс: /prompt reset. Молча."""
    await delete_command(update)
    cfg = get_chat_cfg(context, update.effective_chat.id)
    if not context.args:
        logger.info(
            "📝 Текущий промт (чат %s): %s...",
            update.effective_chat.id, cfg["prompt"][:150],
        )
        return

    text = " ".join(context.args)
    if text.lower() == "reset":
        cfg["prompt"] = DEFAULT_PROMPT
        logger.info("📝 Промт сброшен на дефолт (чат %s)", update.effective_chat.id)
    else:
        cfg["prompt"] = text
        logger.info("📝 Промт обновлён (чат %s)", update.effective_chat.id)
    persist(context, update.effective_chat.id)


async def cmd_status(update, context):
    """Показывает текущие настройки чата — молча, в консоль."""
    await delete_command(update)
    cfg = get_chat_cfg(context, update.effective_chat.id)
    target = f"id {cfg['target_id']}" if cfg["target_id"] else "не выбран"
    key_state = "задан" if OPENROUTER_API_KEY else "НЕ задан (см. .env)"
    proxy_state = PROXY_URL or "нет (напрямую)"
    logger.info(
        "📊 Чат %s | кент: %s | модель: %s | ключ: %s | прокси: %s",
        update.effective_chat.id, target, cfg["model"], key_state, proxy_state,
    )
    logger.info("📝 Промт: %s", cfg["prompt"][:200])


# ================= ГЛАВНАЯ ЛОГИКА =================
async def roast_handler(update, context):
    """Каждое сообщение кента улетает в модель и возвращается подколом."""
    message = update.effective_message
    if message is None or not message.text:
        return  # не текстовый апдейт (правка сообщения, медиа и т.п.)
    cfg = get_chat_cfg(context, message.chat.id)

    if cfg["target_id"] is None or message.from_user.id != cfg["target_id"]:
        logger.debug(
            "🙈 Игнор: %s (id %s), цель %s",
            message.from_user.first_name,
            message.from_user.id,
            cfg["target_id"],
        )
        return  # это не кент, игнорим

    user_name = message.from_user.first_name or "Кент"
    logger.info("📨 Кент %s: %s", user_name, message.text[:200])

    if not OPENROUTER_API_KEY:
        await message.reply_text(
            "OPENROUTER_API_KEY не задан в .env — стебать не выйдет."
        )
        return

    await context.bot.send_chat_action(
        chat_id=message.chat.id, action=ChatAction.TYPING
    )
    logger.info("🧠 Спрашиваю %s...", cfg["model"])
    try:
        answer = await ask_openrouter(
            cfg["model"], cfg["prompt"], user_name, message.text
        )
    except httpx.HTTPStatusError as e:
        logger.error("❌ OpenRouter HTTP %s: %s", e.response.status_code, e)
        await message.reply_text(error_hint(e.response.status_code))
        return
    except (httpx.RequestError, KeyError, IndexError, TypeError) as e:
        logger.error("❌ Запрос к OpenRouter не прошёл: %s", e)
        await message.reply_text("OpenRouter не ответил. Хуй знает почему, попробуй ещё.")
        return

    logger.info("💬 Ответ: %s", answer[:200].replace("\n", " "))
    if len(answer) > 4000:
        answer = answer[:4000] + "…"

    await message.reply_text(answer, reply_to_message_id=message.message_id)
    logger.info("✅ Ответ отправлен кенту")


# ================= ЗАПУСК =================
async def post_init(application):
    """Срабатывает после подключения к Telegram — значит бот реально жив."""
    me = await application.bot.get_me()
    print(f"✅ Бот @{me.username} подключён к Telegram и слушает сообщения", flush=True)
    print("   (чтобы остановить: Ctrl+C)", flush=True)


async def post_shutdown(application):
    print("🛑 Бот остановлен", flush=True)


def wait_for_network() -> None:
    """Ждём, пока прокси/сеть поднимутся, вместо падения со странным трейсом."""
    if not PROXY_URL:
        return
    while True:
        try:
            with httpx.Client(timeout=10, proxy=PROXY_URL) as client:
                response = client.get("https://api.telegram.org")
            if response.status_code < 500:
                print("🌐 Прокси в порядке, запускаюсь", flush=True)
                return
        except Exception:
            pass
        print(
            f"⏳ Не достучался до Telegram через {PROXY_URL} — жду 5 секунд "
            "(прокси-клиент запущен? порт совпадает?)",
            flush=True,
        )
        time.sleep(5)


def main():
    if not BOT_TOKEN:
        print("❌ BOT_TOKEN не найден! Добавь в .env: BOT_TOKEN=твой_токен", flush=True)
        return
    if not OPENROUTER_API_KEY:
        print("⚠️  OPENROUTER_API_KEY не задан — рофлов не будет.", flush=True)
        print("   Добавь в .env: OPENROUTER_API_KEY=sk-or-v1-...")

    builder = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
    )
    if PROXY_URL:
        # Прокси для Telegram API: и для getUpdates, и для обычных запросов
        builder = builder.proxy(PROXY_URL).get_updates_proxy(PROXY_URL)
        print(f"🛰 Прокси включён: {PROXY_URL}", flush=True)
    application = builder.build()

    application.add_handler(CommandHandler("model", cmd_model))
    application.add_handler(CommandHandler("target", cmd_target))
    application.add_handler(CommandHandler("prompt", cmd_prompt))
    application.add_handler(CommandHandler("status", cmd_status))
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, roast_handler)
    )
    application.add_error_handler(on_error)

    print("🐷 Пиздаблятор 2.0 готов стебать кента", flush=True)
    print("Команды: /target — выбрать кента, /model — модель OpenRouter,")
    print("         /prompt — стиль стёба, /status — что настроено")

    wait_for_network()

    print("Подключаюсь к Telegram...", flush=True)
    try:
        application.run_polling()
    except NetworkError as e:
        print(f"❌ Telegram недоступен: {e}", flush=True)
        print(
            f"   Проверь прокси {PROXY_URL or '— не задан'}: клиент запущен? "
            "порт совпадает с PROXY_URL?",
            flush=True,
        )


if __name__ == "__main__":
    main()
