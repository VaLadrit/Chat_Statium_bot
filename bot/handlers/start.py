"""Обработчик команды /start с инструкцией по экспорту чата."""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.states.session import ReportStates

START_TEXT = (
    "Как получить статистику чата:\n\n"
    "1. Откройте Telegram Desktop.\n"
    "2. Перейдите в нужный личный чат -> Три точки -> "
    "«Экспорт истории чата».\n"
    "3. Снимите галочки со скачивания медиафайлов (для быстроты).\n"
    "4. Выберите формат: JSON.\n"
    "5. Отправьте полученный файл result.json в этот бот."
)


async def start_handler(message: Message, state: FSMContext) -> None:
    """Отправляет инструкцию и переводит бота в ожидание файла."""
    await state.clear()
    await state.set_state(ReportStates.waiting_for_file)
    await message.answer(START_TEXT)


def build_router() -> Router:
    """Создаёт роутер с обработчиками команды /start."""
    router = Router(name="start")
    router.message.register(start_handler, Command("start"))
    return router


router = build_router()
