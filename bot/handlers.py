import html
import re

from telegram import LinkPreviewOptions, Message, Update
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from bot.formatter import format_result
from pipeline.orchestrator import PipelineError, get_pipeline
from utils.logger import get_logger
from utils.validators import extract_reel_urls

logger = get_logger(__name__)

NO_PREVIEW = LinkPreviewOptions(is_disabled=True)

START_TEXT = (
    "Hi! I'm ReelMind AI.\n\n"
    "Send me a public Instagram Reel link and I'll reply with a summary, key takeaways, "
    "tools mentioned and action items.\n\n"
    "Example:\nhttps://www.instagram.com/reel/XXXXXXXXXXX/\n\n"
    "Type /help for more details."
)

HELP_TEXT = (
    "How to use ReelMind AI\n\n"
    "Send an Instagram Reel link (instagram.com/reel/...). I read the caption, the spoken "
    "audio and the hashtags, and send back:\n"
    "- a short summary and a detailed one\n"
    "- key takeaways\n"
    "- tools or apps mentioned\n"
    "- category, keywords and action items\n\n"
    "Good to know:\n"
    "- Only public reels work.\n"
    "- A new reel takes up to a minute. A reel I've already analyzed comes back instantly.\n"
    "- If your message has several links, I analyze the first one.\n"
    "- Hindi and Hinglish reels work, but speech recognition is less accurate there, "
    "so I rely more on the caption."
)

NO_LINK_TEXT = (
    "Send me an Instagram Reel link and I'll analyze it.\n\n"
    "Example:\nhttps://www.instagram.com/reel/XXXXXXXXXXX/"
)

WORKING_TEXT = "Analyzing your reel... this can take up to a minute."
GENERIC_ERROR_TEXT = "Something went wrong on my side. Please try again."

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(START_TEXT, link_preview_options=NO_PREVIEW)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(HELP_TEXT, link_preview_options=NO_PREVIEW)

def _plain(text: str) -> str:
    """HTML message -> plain text (used only if Telegram rejects the HTML)."""
    return html.unescape(re.sub(r"<[^>]+>", "", text))


async def _edit(status: Message, text: str) -> None:
    """Edit the 'working' message into the result, falling back to plain text."""
    try:
        await status.edit_text(text, parse_mode=ParseMode.HTML, link_preview_options=NO_PREVIEW)
    except BadRequest as e:
        logger.warning("Telegram rejected HTML (%s); sending plain text", e)
        await status.edit_text(_plain(text), link_preview_options=NO_PREVIEW)


async def _reply(message: Message, text: str) -> None:
    try:
        await message.reply_text(text, parse_mode=ParseMode.HTML, link_preview_options=NO_PREVIEW)
    except BadRequest as e:
        logger.warning("Telegram rejected HTML (%s); sending plain text", e)
        await message.reply_text(_plain(text), link_preview_options=NO_PREVIEW)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message or not message.text:
        return

    urls = extract_reel_urls(message.text)
    if not urls:
        # In groups, stay quiet unless a reel link was sent.
        if message.chat.type == ChatType.PRIVATE:
            await message.reply_text(NO_LINK_TEXT, link_preview_options=NO_PREVIEW)
        return

    logger.info("Reel request from chat %s: %s", message.chat_id, urls[0])
    status = await message.reply_text(WORKING_TEXT)

    try:
        result = await get_pipeline().process(urls[0])
    except PipelineError as e:
        await status.edit_text(str(e), link_preview_options=NO_PREVIEW)
        return
    except Exception:
        logger.exception("Unexpected error while processing %s", urls[0])
        await status.edit_text(GENERIC_ERROR_TEXT)
        return

    parts = format_result(result)
    await _edit(status, parts[0])
    for extra in parts[1:]:
        await _reply(message, extra)

async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Last-resort logger for errors raised inside handlers."""
    logger.error("Unhandled error in bot", exc_info=context.error)


def setup_handlers(application: Application) -> None:
    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_error_handler(on_error)
    logger.info("Telegram handlers registered")