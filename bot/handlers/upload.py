"""Обработчик загрузки и валидации JSON-экспорта чата."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.config import MAX_FILE_SIZE
from bot.keyboards.inline import main_menu_keyboard
from bot.states.session import ReportStates
from core.models import ReportConfig
from core.parser import ParserError, TelegramParser

logger = logging.getLogger(__name__)

NON_JSON_TEXT = (
    "Пожалуйста, отправьте файл экспорта Telegram в формате JSON "
    "(result.json)."
)
FILE_TOO_LARGE_TEXT = (
    "Файл превышает лимит 20 МБ. "
    "Пожалуйста, экспортируйте историю без медиафайлов."
)
DOWNLOAD_ERROR_TEXT = (
    "Не удалось скачать файл. Попробуйте отправить его ещё раз."
)


async def upload_handler(message: Message, state: FSMContext, bot: Bot) -> None:
    """Скачивает файл, парсит его и открывает настройки отчёта."""
    document = message.document
    file_name = document.file_name or ""
    if not file_name.lower().endswith(".json"):
        await message.answer(NON_JSON_TEXT)
        return

    if document.file_size is not None and document.file_size > MAX_FILE_SIZE:
        await message.answer(FILE_TOO_LARGE_TEXT)
        return

    try:
        downloaded = await bot.download(document)
        raw_content = _read_content(downloaded)
    except Exception:
        logger.exception("Не удалось скачать загруженный файл")
        await state.set_data({})
        await state.set_state(ReportStates.waiting_for_file)
        await message.answer(DOWNLOAD_ERROR_TEXT)
        return

    if len(raw_content) > MAX_FILE_SIZE:
        await message.answer(FILE_TOO_LARGE_TEXT)
        return

    user = message.from_user
    parser = TelegramParser(
        requester_id=user.id if user is not None else None,
        requester_username=user.username if user is not None else None,
    )

    try:
        parse_result = parser.parse(raw_content)
    except ParserError as error:
        reason = str(error).rstrip(" .")
        await state.set_data({})
        await state.set_state(ReportStates.waiting_for_file)
        await message.answer(
            f"Ошибка обработки файла: {reason}. "
            "Попробуйте сделать экспорт заново."
        )
        return

    await state.update_data(
        parse_result=parse_result,
        config=ReportConfig(),
    )
    await state.set_state(ReportStates.configuring)
    await message.answer(
        "Настройки отчёта:",
        reply_markup=main_menu_keyboard(),
    )


def build_router() -> Router:
    """Создаёт роутер с обработчиком загрузки файла."""
    router = Router(name="upload")
    router.message.register(upload_handler, F.document)
    return router


router = build_router()


def _read_content(downloaded: object) -> bytes:
    """Извлекает байты из результата ``Bot.download``."""
    if isinstance(downloaded, (bytes, bytearray)):
        return bytes(downloaded)
    reader = getattr(downloaded, "read", None)
    if callable(reader):
        seek = getattr(downloaded, "seek", None)
        if callable(seek):
            seek(0)
        return reader()
    return bytes(downloaded)  # type: ignore[arg-type]
