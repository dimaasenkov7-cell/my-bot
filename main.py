
import os
import re
import json
import requests

from bs4 import BeautifulSoup
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters
)

TOKEN = os.getenv("BOT_TOKEN")


def get_images(url):
    headers = {
        "User-Agent": "Mozilla/5.0"
    }

    response = requests.get(
        url,
        headers=headers,
        timeout=20
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    images = []

    for tag in soup.find_all("meta"):
        if tag.get("property") == "og:image":
            images.append(tag.get("content", ""))

    for tag in soup.find_all("img"):
        src = tag.get("src") or tag.get("data-src")
        if src:
            images.append(requests.compat.urljoin(url, src))

    result = []

    for image in images:
        if image.startswith("https://") and image not in result:
            result.append(image)

    return result[:10]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Отправь мне ссылку на объявление Avito."
    )


async def handle_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text.strip()

    if not re.match(r"^https?://(www\.)?avito\.ru/", url):
        await update.message.reply_text(
            "Отправь корректную ссылку Avito."
        )
        return

    await update.message.reply_text("Ищу фотографии...")

    try:
        images = get_images(url)

        if not images:
            await update.message.reply_text(
                "Не удалось найти фотографии. Возможно, Avito "
                "не предоставляет их в открытой версии страницы."
            )
            return

        sent = 0

        for image in images:
            try:
                response = requests.get(
                    image,
                    headers={"User-Agent": "Mozilla/5.0"},
                    timeout=20
                )
                response.raise_for_status()

                if len(response.content) > 10 * 1024 * 1024:
                    continue

                await update.message.reply_photo(
                    photo=response.content
                )
                sent += 1

            except Exception:
                continue

        await update.message.reply_text(
            f"Готово! Отправлено фотографий: {sent}"
        )

    except Exception as error:
        await update.message.reply_text(
            "Не удалось обработать объявление. "
            "Попробуй другую ссылку."
        )


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_link)
    )

    app.run_polling()


if __name__ == "__main__":
    main()
