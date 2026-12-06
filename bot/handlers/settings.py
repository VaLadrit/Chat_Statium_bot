"""Обработчики меню настроек и генерации отчёта."""

from __future__ import annotations

import asyncio
import io
import logging

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InputMediaPhoto,
)

from bot.keyboards.inline import (
    CALLBACK_GENERATE,
    CALLBACK_MAIN_MENU,
    CALLBACK_SECTION_PREFIX,
    CALLBACK_TOGGLE_PREFIX,
    SECTION_FIELDS,
    SECTION_TITLES,
    main_menu_keyboard,
    section_keyboard,
)
from bot.states.session import ReportStates
from core.analyzer import ChatAnalyzer
from core.formatter import ChatFormatter, balance_html_chunks
from core.models import ReportConfig
from core.parser import ParseResult
from core.visualizer import ChatVisualizer

logger = logging.getLogger(__name__)

UPLOAD_REQUIRED_TEXT = "Сначала загрузите файл экспорта чата."
UNKNOWN_SETTING_TEXT = "Неизвестная настройка."
GENERATING_TEXT = "Генерирую карточки и отчёт..."
GENERATION_ERROR_TEXT = (
    "Не удалось сгенерировать отчёт. Попробуйте загрузить файл заново."
)


def _build_report(
    parse_result: ParseResult,
    config: ReportConfig,
) -> tuple[io.BytesIO, io.BytesIO, list[str]]:
    """Считает статистику и готовит изображения и части текста в фоне."""
    overall = ChatAnalyzer().analyze(
        parse_result.messages,
        parse_result.participants,
    )
    visualizer = ChatVisualizer()
    return (
        visualizer.render_title_card(overall),
        visualizer.render_heatmap(overall),
        ChatFormatter().format_chunks(overall, config),
    )


async def open_section_handler(callback: CallbackQuery, state: FSMContext) -> None:
    """Показывает экран раздела с тумблерами метрик."""
    data = await state.get_data()
    config = data.get("config")
    if not isinstance(config, ReportConfig):
        await callback.answer(UPLOAD_REQUIRED_TEXT, show_alert=True)
        return

    section = callback.data.removeprefix(CALLBACK_SECTION_PREFIX)
    title = dict(SECTION_TITLES).get(section)
    if title is None:
        await callback.answer(UNKNOWN_SETTING_TEXT, show_alert=True)
        return

    await state.set_state(ReportStates.configuring)
    await callback.message.edit_text(
        f"{title}\nВыберите метрики отчёта:",
        reply_markup=section_keyboard(section, config),
    )
    await callback.answer()


async def toggle_metric_handler(callback: CallbackQuery, state: FSMContext) -> None:
    """Инвертирует флаг метрики и обновляет клавиатуру раздела."""
    data = await state.get_data()
    config = data.get("config")
    if not isinstance(config, ReportConfig):
        await callback.answer(UPLOAD_REQUIRED_TEXT, show_alert=True)
        return

    field = callback.data.removeprefix(CALLBACK_TOGGLE_PREFIX)
    if field not in ReportConfig.model_fields:
        await callback.answer(UNKNOWN_SETTING_TEXT, show_alert=True)
        return

    updated = config.model_copy(
        update={field: not getattr(config, field)}
    )
    data["config"] = updated
    await state.set_data(data)

    section = next(
        section
        for section, fields in SECTION_FIELDS.items()
        if field in fields
    )
    await callback.message.edit_reply_markup(
        reply_markup=section_keyboard(section, updated)
    )
    await callback.answer()


async def back_to_main_handler(callback: CallbackQuery, state: FSMContext) -> None:
    """Возвращает пользователя на главный экран настроек."""
    await state.set_state(ReportStates.configuring)
    await callback.message.edit_text(
        "Настройки отчёта:\nВыберите раздел или сгенерируйте отчёт.",
        reply_markup=main_menu_keyboard(),
    )
    await callback.answer()


async def generate_report_handler(
    callback: CallbackQuery,
    state: FSMContext,
    bot: Bot,
) -> None:
    """Строит статистику, отправляет карточки и текстовый отчёт."""
    data = await state.get_data()
    parse_result = data.get("parse_result")
    if parse_result is None:
        await callback.answer(UPLOAD_REQUIRED_TEXT, show_alert=True)
        return

    config = data.get("config")
    if not isinstance(config, ReportConfig):
        config = ReportConfig()

    try:
        await callback.message.edit_text(GENERATING_TEXT)
    except Exception:
        logger.warning("Не удалось обновить сообщение о генерации")
        await callback.message.answer(GENERATING_TEXT)
    await callback.answer()
    await state.set_state(ReportStates.generating)

    try:
        title_card, heatmap, chunks = await asyncio.to_thread(
            _build_report,
            parse_result,
            config,
        )

        chat_id = callback.message.chat.id
        await bot.send_media_group(
            chat_id=chat_id,
            media=[
                InputMediaPhoto(
                    media=BufferedInputFile(
                        title_card.getvalue(),
                        filename="title.png",
                    )
                ),
                InputMediaPhoto(
                    media=BufferedInputFile(
                        heatmap.getvalue(),
                        filename="heatmap.png",
                    )
                ),
            ],
        )

        for chunk in balance_html_chunks(chunks):
            await bot.send_message(
                chat_id=chat_id,
                text=chunk,
                parse_mode="HTML",
            )
    except Exception:
        logger.exception("Не удалось сгенерировать отчёт")
        await state.clear()
        await callback.message.answer(GENERATION_ERROR_TEXT)
        return

    await state.clear()


def build_router() -> Router:
    """Создаёт роутер с обработчиками меню настроек и генерации."""
    router = Router(name="settings")
    router.callback_query.register(
        open_section_handler,
        F.data.startswith(CALLBACK_SECTION_PREFIX),
    )
    router.callback_query.register(
        toggle_metric_handler,
        F.data.startswith(CALLBACK_TOGGLE_PREFIX),
    )
    router.callback_query.register(
        back_to_main_handler,
        F.data == CALLBACK_MAIN_MENU,
    )
    router.callback_query.register(
        generate_report_handler,
        F.data == CALLBACK_GENERATE,
    )
    return router


router = build_router()
