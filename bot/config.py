"""Конфигурация Telegram-бота «Chat Stats»."""

from __future__ import annotations

import os

from pydantic import BaseModel

MAX_FILE_SIZE = 20 * 1024 * 1024


class Config(BaseModel):
    """Настройки запуска бота."""

    bot_token: str
    max_file_size: int = MAX_FILE_SIZE


def load_config() -> Config:
    """Читает конфигурацию из переменных окружения."""
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("Не задана переменная окружения BOT_TOKEN.")
    return Config(bot_token=bot_token)
