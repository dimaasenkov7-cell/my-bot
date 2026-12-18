
import os
import re
import json
import logging
import asyncio
import requests

from urllib.parse import urljoin, urlparse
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

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,"
              "application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8",
}


def get_images(url):
    session = requests.Session()
    session.headers.update(HEADERS)

    response = session.get(url, timeout=25)
    response.raise_for_status()

    logger.info(
        "Avito response: status=%s, url=%s",
        response.status_code,
        response.url
    )

    soup = BeautifulSoup(response.text, "html.parser")
    images = []

    def add_image(value):
        if not isinstance(value, str):
            return

        value = value.strip()

        if value.startswith("//"):
            value = "https:" + value
        else:
            value = urljoin(response.url, value)

        parsed = urlparse(value)

        if (
            parsed.scheme in ("http", "https")
            and parsed.netloc
            and parsed.hostname
            and (
                parsed.hostname == "avito.ru"
                or parsed.hostname.endswith(".avito.ru")
                or parsed.hostname in (
                    "img.avito.st",
                    "www.avito.st"
                )
                or parsed.hostname.endswith(".avito.st")
            )
            and value not in images
        ):
            images.append(value)

    # Open Graph и Twitter
    for tag in soup.find_all("meta"):
        prop = (
            tag.get("property")
            or tag.get("name")
            or ""
        ).lower()

        if prop in ("og:image", "twitter:image"):
            add_image(tag.get("content"))

    # JSON-LD
    def extract_json_images(data):
        if isinstance(data, dict):
            image = data.get("image")

            if isinstance(image, str):
                add_image(image)

            elif isinstance(image, list):
                for item in image:
                    extract_json_images(item)

            elif isinstance(image, dict):
                extract_json_images(image)

            for value in data.values():
                if isinstance(value, (dict, list)):
                    extract_json_images(value)

        elif isinstance(data, list):
            for item in data:
                extract_json_images(item)

    for script in soup.find_all(
        "script",
        type="application/ld+json"
    ):
        try:
            data = json.loads(script.string or script.get_text())
            extract_json_images(data)
        except (ValueError, TypeError):
            continue

    # Обычные изображения
    for tag in soup.find_all("img"):
        for attr in ("src", "data-src", "data-original"):
            add_image(tag.get(attr))

        srcset = tag.get("srcset")

        if srcset:
            for item in srcset.split(","):
                add_image(item.strip().split()[0])

    logger.info("Found images: %s", len(images))

    return images[:10]


def download_image(url, page_url):
    response = requests.get(
        url,
        headers={
            **HEADERS,
            "Referer": page_url
        },
        timeout=25
    )

    response.raise_for_status()

    content_type = response.headers.get(
        "Content-Type", ""
    ).lower()

    if not content_type.startswith("image/"):
        raise ValueError(
            f"Получен не файл изображения: {content_type}"
        )

    if len(response.content) > 10 * 1024 * 1024:
        raise ValueError("Изображение больше 10 МБ")

    return response.content


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Отправь мне ссылку на объявление Avito."
    )


async def handle_link(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    url = update.message.text.strip()

    parsed = urlparse(url)

    if (
        parsed.scheme not in ("http", "https")
        or parsed.hostname not in ("avito.ru", "www.avito.ru")
    ):
        await update.message.reply_text(
            "Отправь корректную ссылку Avito."
        )
        return

    await update.message.reply_text(
        "Ищу фотографии..."
    )

    try:
        images = await asyncio.to_thread(
            get_images, url
        )

        if not images:
            await update.message.reply_text(
                "Не удалось найти фотографии. "
                "Возможно, Avito ограничил доступ "
                "к странице или фотографии загружаются динамически."
            )
            return

        sent = 0

        for image in images:
            try:
                photo = await asyncio.to_thread(
                    download_image,
                    image,
                    url
                )

                await update.message.reply_photo(
                    photo=photo
                )

                sent += 1

            except Exception as error:
                logger.warning(
                    "Image download failed: %s | %s",
                    image,
                    error
                )

        await update.message.reply_text(
            f"Готово! Отправлено фотографий: {sent}"
        )

    except requests.exceptions.HTTPError as error:
        logger.exception("Avito HTTP error")

        status = (
            error.response.status_code
            if error.response is not None
            else "unknown"
        )

        await update.message.reply_text(
            f"Avito вернул ошибку HTTP {status}. "
            "Возможно, доступ к странице ограничен."
        )

    except Exception as error:
        logger.exception("Processing error")

        await update.message.reply_text(
            f"Ошибка обработки: {type(error).__name__}. "
            "Подробности находятся в логах Railway."
        )


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(
        CommandHandler("start", start)
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_link
        )
    )

    logger.info("Bot is starting...")

    app.run_polling()


if __name__ == "__main__":
    main()
