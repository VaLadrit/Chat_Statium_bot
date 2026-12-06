"""Точка входа и сборка Telegram-бота «Chat Stats»."""

from __future__ import annotations

import asyncio

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from bot.config import load_config
from bot.handlers import settings, start, upload


def create_bot(token: str) -> Bot:
    """Создаёт экземпляр бота с указанным токеном."""
    return Bot(token=token)


def create_dispatcher() -> Dispatcher:
    """Создаёт диспетчер с MemoryStorage и всеми роутерами."""
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(start.build_router())
    dispatcher.include_router(upload.build_router())
    dispatcher.include_router(settings.build_router())
    return dispatcher


async def main() -> None:
    """Запускает бота в режиме поллинга."""
    config = load_config()
    bot = create_bot(config.bot_token)
    dispatcher = create_dispatcher()
    await dispatcher.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
