"""Общие фикстуры тестов.

Фикстуры генерируют синтетические экспорты Telegram Desktop (``result.json``),
приближенные по структуре к реальному файлу: диалог двух участников, медиа,
пересланные сообщения, реплаи, служебные сообщения и разные даты/время.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable

import pytest

ALICE_ID = "user1001"
ALICE_NAME = "Алиса"
BOB_ID = "user1002"
BOB_NAME = "Боб"
CHARLIE_ID = "user1003"
CHARLIE_NAME = "Чарли"


def _iso_to_unixtime(date: str) -> str:
    """Переводит ISO-дату экспорта в строковый ``date_unixtime``."""
    parsed = datetime.fromisoformat(date).replace(tzinfo=timezone.utc)
    return str(int(parsed.timestamp()))


def _build_message(
    message_id: int,
    *,
    sender_id: str,
    sender_name: str,
    date: str,
    text: str | list[Any] = "",
    **extra: Any,
) -> dict[str, Any]:
    """Собирает сообщение в формате экспорта Telegram Desktop."""
    if isinstance(text, list):
        text_entities = [
            {"type": "plain", "text": part} if isinstance(part, str) else dict(part)
            for part in text
        ]
    else:
        text_entities = [{"type": "plain", "text": text}]

    message: dict[str, Any] = {
        "id": message_id,
        "type": "message",
        "date": date,
        "date_unixtime": _iso_to_unixtime(date),
        "from": sender_name,
        "from_id": sender_id,
        "text": text,
        "text_entities": text_entities,
    }
    message.update(extra)
    return message


@pytest.fixture
def make_message() -> Callable[..., dict[str, Any]]:
    """Фабрика отдельных сообщений для построения нестандартных экспортов."""

    def factory(
        message_id: int,
        *,
        sender_id: str = ALICE_ID,
        sender_name: str = ALICE_NAME,
        date: str = "2024-03-04T09:15:00",
        text: str | list[Any] = "",
        **extra: Any,
    ) -> dict[str, Any]:
        return _build_message(
            message_id,
            sender_id=sender_id,
            sender_name=sender_name,
            date=date,
            text=text,
            **extra,
        )

    return factory


@pytest.fixture
def make_result_json() -> Callable[..., dict[str, Any]]:
    """Фабрика полного ``result.json`` с произвольным набором сообщений."""

    def factory(
        messages: list[dict[str, Any]],
        *,
        name: str = "Тестовый чат",
        chat_type: str = "personal_chat",
        chat_id: int = 123456789,
    ) -> dict[str, Any]:
        return {
            "name": name,
            "type": chat_type,
            "id": chat_id,
            "messages": list(messages),
        }

    return factory


@pytest.fixture
def sample_result_json() -> dict[str, Any]:
    """Типичный экспорт личного диалога двух участников.

    Содержит:
    - обычные текстовые сообщения;
    - ссылку внутри текста и текст, разбитый на entities (list);
    - пересланное сообщение (``forwarded_from``);
    - реплаи (``reply_to_message_id``);
    - медиа: фото, стикер, голосовое, видео;
    - служебное сообщение (``type == "service"``);
    - сообщения в разное время суток и на разных днях недели.
    """
    messages: list[dict[str, Any]] = [
        _build_message(
            1,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-03-04T09:15:00",
            text="Привет! Как дела? https://example.com",
        ),
        _build_message(
            2,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-03-04T09:20:00",
            text="Отлично, а у тебя всё хорошо?",
            reply_to_message_id=1,
        ),
        _build_message(
            3,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-03-04T10:05:00",
            text="Пересланное сообщение",
            forwarded_from=CHARLIE_NAME,
        ),
        _build_message(
            4,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-03-05T06:30:00",
            text="",
            media_type="photo",
            photo="(File not included. Change data export settings)",
        ),
        _build_message(
            5,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-03-05T06:35:00",
            text="",
            media_type="sticker",
            sticker_emoji="🙂",
            file="(File not included. Change data export settings)",
        ),
        _build_message(
            6,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-03-06T23:50:00",
            text="",
            media_type="voice_message",
            file="(File not included. Change data export settings)",
            duration_seconds=12,
        ),
        {
            "id": 7,
            "type": "service",
            "date": "2024-03-07T00:10:00",
            "date_unixtime": _iso_to_unixtime("2024-03-07T00:10:00"),
            "actor": ALICE_NAME,
            "actor_id": ALICE_ID,
            "action": "pin_message",
            "text": "Алиса закрепила сообщение",
        },
        _build_message(
            8,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-03-09T18:00:00",
            text=[
                "Смотри: ",
                {"type": "link", "text": "https://example.org"},
                " — это интересно",
            ],
        ),
        _build_message(
            9,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-03-10T11:00:00",
            text="",
            media_type="video_file",
            file="(File not included. Change data export settings)",
        ),
        _build_message(
            10,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-03-11T09:00:00",
            text="Поехали!",
        ),
        _build_message(
            11,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-03-11T09:05:00",
            text="Поехали!",
            reply_to_message_id=10,
        ),
        _build_message(
            12,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-03-12T02:00:00",
            text="Поздно уже",
        ),
    ]

    return {
        "name": "Алиса & Боб",
        "type": "personal_chat",
        "id": 123456789,
        "messages": messages,
    }


@pytest.fixture
def sample_result_json_bytes(sample_result_json: dict[str, Any]) -> bytes:
    """Тот же экспорт, сериализованный в UTF-8 байты (как загруженный файл)."""
    return json.dumps(sample_result_json, ensure_ascii=False, indent=2).encode("utf-8")


@pytest.fixture
def group_result_json(
    make_message: Callable[..., dict[str, Any]],
    make_result_json: Callable[..., dict[str, Any]],
) -> dict[str, Any]:
    """Экспорт группового чата с тремя участниками и явным топ-2.

    Алиса — 4 сообщения, Боб — 3, Чарли — 1. Это позволяет проверять
    автоматический выбор двух самых активных участников.
    """
    messages = [
        make_message(
            1,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-04-01T10:00:00",
            text="Первое сообщение Алисы",
        ),
        make_message(
            2,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-04-01T10:05:00",
            text="Первое сообщение Боба",
        ),
        make_message(
            3,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-04-01T10:10:00",
            text="Второе сообщение Алисы",
        ),
        make_message(
            4,
            sender_id=CHARLIE_ID,
            sender_name=CHARLIE_NAME,
            date="2024-04-01T10:15:00",
            text="Единственное сообщение Чарли",
        ),
        make_message(
            5,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-04-02T11:00:00",
            text="Третье сообщение Алисы",
        ),
        make_message(
            6,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-04-02T11:05:00",
            text="Второе сообщение Боба",
        ),
        make_message(
            7,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-04-02T11:10:00",
            text="Четвертое сообщение Алисы",
        ),
        make_message(
            8,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-04-02T11:15:00",
            text="Третье сообщение Боба",
        ),
    ]
    return make_result_json(messages, name="Групповой чат", chat_type="private_group")
