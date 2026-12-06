"""Фабрики Inline-клавиатур главного экрана и разделов настроек."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from core.models import ReportConfig

CALLBACK_MAIN_MENU = "settings:main"
CALLBACK_GENERATE = "settings:generate"
CALLBACK_SECTION_PREFIX = "settings:section:"
CALLBACK_TOGGLE_PREFIX = "settings:toggle:"

# Порядок разделов и метрик соответствует структуре ReportConfig из SPEC.md.
SECTION_TITLES: tuple[tuple[str, str], ...] = (
    ("activity", "Базовая активность"),
    ("time", "Время и диалоги"),
    ("lexis", "Лексика и текст"),
    ("media", "Медиа и интерактив"),
)

SECTION_FIELDS: dict[str, tuple[str, ...]] = {
    "activity": (
        "total_messages",
        "avg_message_length_chars",
        "avg_words_per_message",
    ),
    "time": (
        "words_by_day_and_hour",
        "dialogue_openers",
    ),
    "lexis": (
        "top_words",
        "top_letters",
        "profanity_and_parasites",
    ),
    "media": ("media_and_stickers",),
}

METRIC_LABELS: dict[str, str] = {
    "total_messages": "Сообщений",
    "avg_message_length_chars": "Средняя длина сообщения",
    "avg_words_per_message": "Среднее число слов",
    "words_by_day_and_hour": "Слова по дням и часам",
    "dialogue_openers": "Открытия дня и беседы",
    "top_words": "Топ слов",
    "top_letters": "Топ букв",
    "profanity_and_parasites": "Мат и слова-паразиты",
    "media_and_stickers": "Медиа и стикеры",
}

_CHECKED = "[x] "
_UNCHECKED = "[ ] "


def main_menu_keyboard() -> InlineKeyboardMarkup:
    """Главный экран настроек: разделы и запуск генерации."""
    rows = [
        [
            InlineKeyboardButton(
                text=title,
                callback_data=f"{CALLBACK_SECTION_PREFIX}{section}",
            )
        ]
        for section, title in SECTION_TITLES
    ]
    rows.append(
        [InlineKeyboardButton(text="Сгенерировать отчёт", callback_data=CALLBACK_GENERATE)]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def section_keyboard(section: str, config: ReportConfig) -> InlineKeyboardMarkup:
    """Экран раздела: тумблеры метрик и кнопка возврата."""
    fields = SECTION_FIELDS.get(section)
    if fields is None:
        raise ValueError(f"Неизвестный раздел настроек: {section!r}")

    rows = [
        [
            InlineKeyboardButton(
                text=_toggle_text(field, getattr(config, field)),
                callback_data=f"{CALLBACK_TOGGLE_PREFIX}{field}",
            )
        ]
        for field in fields
    ]
    rows.append([InlineKeyboardButton(text="Назад", callback_data=CALLBACK_MAIN_MENU)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _toggle_text(field: str, enabled: bool) -> str:
    prefix = _CHECKED if enabled else _UNCHECKED
    return f"{prefix}{METRIC_LABELS[field]}"
