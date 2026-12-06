"""Pydantic-модели данных экспорта, статистики и настроек отчёта."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class ReportConfig(BaseModel):
    """Управляет включением/выключением отдельных метрик отчёта."""

    # Категория 1: Базовая активность
    total_messages: bool = True
    avg_message_length_chars: bool = True
    avg_words_per_message: bool = True

    # Категория 2: Время и диалоги
    words_by_day_and_hour: bool = True
    dialogue_openers: bool = True

    # Категория 3: Лексика и текст
    top_words: bool = True
    top_letters: bool = True
    profanity_and_parasites: bool = True

    # Категория 4: Медиа и интерактив
    media_and_stickers: bool = True


class ParsedMessage(BaseModel):
    """Валидированное сообщение из экспорта Telegram Desktop."""

    id: int
    date: datetime
    from_id: str
    from_name: str
    text_content: str
    is_forward: bool
    is_reply: bool
    media_type: str | None = None
    links_count: int = 0
    words: list[str] = Field(default_factory=list)
    char_count: int = 0


class ParticipantStats(BaseModel):
    """Агрегированная статистика одного участника диалога."""

    user_id: str
    display_name: str
    is_requester: bool = False

    # Базовые
    total_messages: int = 0
    total_characters: int = 0
    total_words: int = 0
    avg_chars_per_message: float = 0.0
    avg_words_per_message: float = 0.0

    # Диалоги
    day_openings_count: int = 0
    conversation_openings_count: int = 0

    # Лексика
    top_words: list[tuple[str, int]] = Field(default_factory=list)
    top_letters: list[tuple[str, int]] = Field(default_factory=list)
    top_profanity: list[tuple[str, int]] = Field(default_factory=list)
    profanity_count: int = 0
    profanity_percentage: float = 0.0

    # Медиа
    stickers_count: int = 0
    links_count: int = 0
    photos_count: int = 0
    videos_count: int = 0
    voice_count: int = 0
    other_media_count: int = 0


class OverallStats(BaseModel):
    """Общая статистика диалога двух участников."""

    participants: list[ParticipantStats] = Field(min_length=2, max_length=2)
    heatmap_matrix: list[list[int]]
    words_by_weekday: dict[int, dict[str, int]]
    words_by_hour: dict[int, dict[str, int]]

    @field_validator("heatmap_matrix")
    @classmethod
    def _validate_heatmap_matrix(cls, value: list[list[int]]) -> list[list[int]]:
        if len(value) != 7 or any(len(row) != 24 for row in value):
            raise ValueError("heatmap_matrix must be a 7x24 matrix")
        return value
