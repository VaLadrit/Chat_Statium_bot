"""Тесты парсинга и валидации Telegram Desktop JSON (этап 2).

Контракт модуля ``core.parser`` (фиксируется тестами, реализации пока нет):

- ``TelegramParser(requester_id=None, requester_username=None)``;
- ``TelegramParser.parse(raw)`` принимает ``bytes`` или ``str`` с содержимым
  ``result.json``;
- результат имеет атрибуты ``messages`` (список ``ParsedMessage``) и
  ``participants`` (ровно два участника, запросивший отчёт — первым);
- ``InvalidTelegramJsonError`` и ``NotEnoughParticipantsError`` наследуют
  ``ParserError`` и содержат понятное пользователю сообщение.

На этапе Red реализации ``core.parser`` ещё нет, поэтому модуль ожидаемо
падает уже на импорте.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import pytest

from core.models import ParsedMessage
from core.parser import (
    InvalidTelegramJsonError,
    NotEnoughParticipantsError,
    ParserError,
    TelegramParser,
)

ALICE_ID = "user1001"
ALICE_NAME = "Алиса"
BOB_ID = "user1002"
BOB_NAME = "Боб"
CHARLIE_ID = "user1003"


def parse(
    payload: bytes | str,
    *,
    requester_id: int | str | None = None,
    requester_username: str | None = None,
) -> Any:
    """Удобная обёртка над публичным API парсера."""
    return TelegramParser(
        requester_id=requester_id,
        requester_username=requester_username,
    ).parse(payload)


def message_by_id(result: Any, message_id: int) -> ParsedMessage:
    for message in result.messages:
        if message.id == message_id:
            return message
    raise AssertionError(f"Сообщение с id={message_id} отсутствует в результате")


# ---------------------------------------------------------------------------
# Успешный парсинг типичного экспорта
# ---------------------------------------------------------------------------


def test_parser_errors_share_common_base() -> None:
    assert issubclass(InvalidTelegramJsonError, ParserError)
    assert issubclass(NotEnoughParticipantsError, ParserError)
    assert issubclass(ParserError, Exception)


def test_parse_accepts_bytes(sample_result_json_bytes: bytes) -> None:
    result = parse(sample_result_json_bytes)

    assert len(result.messages) == 11
    assert len(result.participants) == 2


def test_parse_accepts_utf8_bom(sample_result_json_bytes: bytes) -> None:
    result = parse(b"\xef\xbb\xbf" + sample_result_json_bytes)

    assert len(result.messages) == 11
    assert len(result.participants) == 2


def test_parse_accepts_str(sample_result_json: dict[str, Any]) -> None:
    payload = json.dumps(sample_result_json, ensure_ascii=False)

    result = parse(payload)

    assert len(result.messages) == 11
    assert len(result.participants) == 2


def test_parse_returns_validated_parsed_messages(
    sample_result_json_bytes: bytes,
) -> None:
    result = parse(sample_result_json_bytes)

    assert isinstance(result.messages, list)
    assert all(isinstance(message, ParsedMessage) for message in result.messages)
    assert all(isinstance(message.date, datetime) for message in result.messages)


def test_parse_returns_exactly_two_participants(
    sample_result_json_bytes: bytes,
) -> None:
    result = parse(sample_result_json_bytes)

    assert len(result.participants) == 2
    assert [participant.user_id for participant in result.participants] == [
        ALICE_ID,
        BOB_ID,
    ]
    assert [participant.display_name for participant in result.participants] == [
        ALICE_NAME,
        BOB_NAME,
    ]
    assert all(participant.is_requester is False for participant in result.participants)


def test_service_messages_are_ignored(sample_result_json_bytes: bytes) -> None:
    result = parse(sample_result_json_bytes)

    # id=7 — служебное сообщение (type == "service").
    assert 7 not in {message.id for message in result.messages}


def test_parser_preserves_messages_order(sample_result_json_bytes: bytes) -> None:
    result = parse(sample_result_json_bytes)

    assert [message.id for message in result.messages] == [
        1,
        2,
        3,
        4,
        5,
        6,
        8,
        9,
        10,
        11,
        12,
    ]


def test_parser_keeps_only_dialogue_participants(
    sample_result_json_bytes: bytes,
) -> None:
    result = parse(sample_result_json_bytes)

    assert {message.from_id for message in result.messages} == {ALICE_ID, BOB_ID}


def test_message_fields_are_mapped(sample_result_json_bytes: bytes) -> None:
    result = parse(sample_result_json_bytes)
    message = message_by_id(result, 1)

    assert message.id == 1
    assert message.date == datetime(2024, 3, 4, 9, 15)
    assert message.from_id == ALICE_ID
    assert message.from_name == ALICE_NAME
    assert message.text_content == "Привет! Как дела? https://example.com"
    assert message.is_forward is False
    assert message.is_reply is False
    assert message.media_type is None


def test_forwarded_message_is_marked(sample_result_json_bytes: bytes) -> None:
    result = parse(sample_result_json_bytes)
    message = message_by_id(result, 3)

    assert message.is_forward is True
    assert message.text_content == "Пересланное сообщение"


def test_reply_message_is_marked(sample_result_json_bytes: bytes) -> None:
    result = parse(sample_result_json_bytes)

    assert message_by_id(result, 2).is_reply is True
    assert message_by_id(result, 11).is_reply is True
    assert message_by_id(result, 10).is_reply is False


@pytest.mark.parametrize(
    ("message_id", "expected_media_type"),
    [
        (4, "photo"),
        (5, "sticker"),
        (6, "voice_message"),
        (9, "video_file"),
    ],
)
def test_media_type_is_preserved(
    sample_result_json_bytes: bytes,
    message_id: int,
    expected_media_type: str,
) -> None:
    result = parse(sample_result_json_bytes)

    assert message_by_id(result, message_id).media_type == expected_media_type


def test_text_from_entity_list_is_concatenated(
    sample_result_json_bytes: bytes,
) -> None:
    result = parse(sample_result_json_bytes)

    assert (
        message_by_id(result, 8).text_content
        == "Смотри: https://example.org — это интересно"
    )


def test_parse_concatenates_plain_and_formatted_entities(
    make_message: Any,
    make_result_json: Any,
) -> None:
    messages = [
        make_message(
            1,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-05-01T10:00:00",
            text=["При", "вет", {"type": "bold", "text": "!"}],
        ),
        make_message(
            2,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-05-01T10:01:00",
            text="Ответ",
        ),
    ]

    result = parse(make_result_json(messages))

    assert message_by_id(result, 1).text_content == "Привет!"


def test_missing_text_is_treated_as_empty(
    make_message: Any,
    make_result_json: Any,
) -> None:
    first = make_message(
        1,
        sender_id=ALICE_ID,
        sender_name=ALICE_NAME,
        date="2024-05-01T10:00:00",
    )
    second = make_message(
        2,
        sender_id=BOB_ID,
        sender_name=BOB_NAME,
        date="2024-05-01T10:01:00",
        text="Ответ",
    )
    del first["text"]
    del first["text_entities"]

    result = parse(make_result_json([first, second]))

    assert message_by_id(result, 1).text_content == ""


def test_media_only_dialogue_is_valid(
    make_message: Any,
    make_result_json: Any,
) -> None:
    messages = [
        make_message(
            1,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-05-01T10:00:00",
            text="",
            media_type="photo",
        ),
        make_message(
            2,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-05-01T10:01:00",
            text="",
            media_type="sticker",
        ),
    ]

    result = parse(make_result_json(messages))

    assert [message.text_content for message in result.messages] == ["", ""]
    assert [message.media_type for message in result.messages] == [
        "photo",
        "sticker",
    ]


# ---------------------------------------------------------------------------
# Выбор топ-2 участников и фоллбэк from_id -> from
# ---------------------------------------------------------------------------


def test_group_chat_selects_two_most_active_participants(
    group_result_json: dict[str, Any],
) -> None:
    result = parse(group_result_json)

    assert [participant.user_id for participant in result.participants] == [
        ALICE_ID,
        BOB_ID,
    ]
    assert len(result.messages) == 7


def test_group_chat_excludes_third_participant_messages(
    group_result_json: dict[str, Any],
) -> None:
    result = parse(group_result_json)

    assert CHARLIE_ID not in {message.from_id for message in result.messages}


def test_from_id_falls_back_to_from_field(
    make_message: Any,
    make_result_json: Any,
) -> None:
    messages = [
        make_message(
            1,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date="2024-05-01T10:00:00",
            text="Привет",
        ),
        make_message(
            2,
            sender_id=BOB_ID,
            sender_name=BOB_NAME,
            date="2024-05-01T10:01:00",
            text="Привет",
        ),
    ]
    for message in messages:
        del message["from_id"]

    result = parse(make_result_json(messages))

    assert {participant.user_id for participant in result.participants} == {
        ALICE_NAME,
        BOB_NAME,
    }
    assert {message.from_id for message in result.messages} == {
        ALICE_NAME,
        BOB_NAME,
    }


# ---------------------------------------------------------------------------
# Определение запросившего пользователя
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("requester_id", [1002, "1002", BOB_ID])
def test_requester_id_matches_from_id(
    sample_result_json_bytes: bytes,
    requester_id: int | str,
) -> None:
    result = parse(sample_result_json_bytes, requester_id=requester_id)

    assert result.participants[0].user_id == BOB_ID
    assert result.participants[0].is_requester is True
    assert result.participants[1].is_requester is False


@pytest.mark.parametrize("requester_username", ["Алиса", "алиса", "@Алиса"])
def test_requester_username_matches_display_name_case_insensitively(
    sample_result_json_bytes: bytes,
    requester_username: str,
) -> None:
    result = parse(
        sample_result_json_bytes,
        requester_username=requester_username,
    )

    assert result.participants[0].user_id == ALICE_ID
    assert result.participants[0].is_requester is True
    assert result.participants[1].is_requester is False


def test_requester_goes_first_even_with_fewer_messages(
    sample_result_json_bytes: bytes,
) -> None:
    # В фикстуре у Боба 6 сообщений, у Алисы 5, но запросила отчёт Алиса.
    result = parse(sample_result_json_bytes, requester_id=1001)

    assert result.participants[0].user_id == ALICE_ID
    assert result.participants[1].user_id == BOB_ID


def test_without_requester_participants_are_ordered_by_characters(
    make_message: Any,
    make_result_json: Any,
) -> None:
    messages = [
        make_message(
            1,
            sender_id="user1",
            sender_name="Краткий",
            date="2024-05-01T10:00:00",
            text="да",
        ),
        make_message(
            2,
            sender_id="user2",
            sender_name="Многословный",
            date="2024-05-01T10:01:00",
            text="очень длинное сообщение с большим количеством символов",
        ),
        make_message(
            3,
            sender_id="user1",
            sender_name="Краткий",
            date="2024-05-01T10:02:00",
            text="нет",
        ),
        make_message(
            4,
            sender_id="user2",
            sender_name="Многословный",
            date="2024-05-01T10:03:00",
            text="ещё одно очень длинное сообщение с большим количеством символов",
        ),
    ]

    result = parse(make_result_json(messages))

    assert [participant.user_id for participant in result.participants] == [
        "user2",
        "user1",
    ]


def test_requester_outside_top_two_marks_nobody_as_requester(
    group_result_json: dict[str, Any],
) -> None:
    result = parse(group_result_json, requester_id=CHARLIE_ID)

    assert [participant.user_id for participant in result.participants] == [
        ALICE_ID,
        BOB_ID,
    ]
    assert all(participant.is_requester is False for participant in result.participants)


# ---------------------------------------------------------------------------
# Ошибки: повреждённый JSON и чужая структура
# ---------------------------------------------------------------------------


def test_invalid_json_raises_specific_error() -> None:
    with pytest.raises(InvalidTelegramJsonError) as exc_info:
        parse(b'{"messages": [}')

    assert "JSON" in str(exc_info.value).upper()
    assert "Traceback" not in str(exc_info.value)


def test_invalid_utf8_raises_invalid_json_error() -> None:
    with pytest.raises(InvalidTelegramJsonError):
        parse(b"\xff\xfe\x00invalid")


@pytest.mark.parametrize(
    "payload",
    [b"[]", b'"text"', b"123", b"null", b"true"],
    ids=["list", "string", "number", "null", "bool"],
)
def test_non_object_json_is_rejected(payload: bytes) -> None:
    with pytest.raises(InvalidTelegramJsonError):
        parse(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "personal_chat"},
        {"type": "personal_chat", "messages": None},
        {"type": "personal_chat", "messages": {}},
        {"type": "personal_chat", "messages": "not a list"},
    ],
    ids=["missing_messages", "null_messages", "object_messages", "string_messages"],
)
def test_missing_or_invalid_messages_key_is_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises(InvalidTelegramJsonError):
        parse(json.dumps(payload, ensure_ascii=False))


@pytest.mark.parametrize(
    "payload",
    [
        {"messages": []},
        {"messages": [], "type": None},
        {"messages": [], "type": ""},
        {"messages": [], "type": 42},
    ],
    ids=["missing_type", "null_type", "empty_type", "numeric_type"],
)
def test_missing_or_invalid_export_type_is_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises(InvalidTelegramJsonError):
        parse(json.dumps(payload, ensure_ascii=False))


def test_non_object_message_entry_is_rejected(
    make_result_json: Any,
) -> None:
    payload = make_result_json(["not a message"])

    with pytest.raises(InvalidTelegramJsonError):
        parse(payload)


def test_message_without_id_is_rejected(
    make_message: Any,
    make_result_json: Any,
) -> None:
    first = make_message(1, date="2024-05-01T10:00:00", text="Первое")
    second = make_message(2, date="2024-05-01T10:01:00", text="Второе")
    del first["id"]

    with pytest.raises(InvalidTelegramJsonError):
        parse(make_result_json([first, second]))


def test_message_with_invalid_date_is_rejected(
    make_message: Any,
    make_result_json: Any,
) -> None:
    first = make_message(1, date="2024-05-01T10:00:00", text="Первое")
    first["date"] = "not-a-date"
    del first["date_unixtime"]
    second = make_message(2, date="2024-05-01T10:01:00", text="Второе")

    with pytest.raises(InvalidTelegramJsonError):
        parse(make_result_json([first, second]))


def test_message_without_sender_data_is_not_counted(
    make_message: Any,
    make_result_json: Any,
) -> None:
    messages = [
        make_message(1, date="2024-05-01T10:00:00", text="Первое"),
        make_message(2, date="2024-05-01T10:01:00", text="Второе"),
    ]
    for message in messages:
        del message["from"]
        del message["from_id"]

    with pytest.raises(NotEnoughParticipantsError):
        parse(make_result_json(messages))


# ---------------------------------------------------------------------------
# Ошибки: недостаточно данных для диалога
# ---------------------------------------------------------------------------


def test_empty_messages_raises_not_enough_participants(
    make_result_json: Any,
) -> None:
    with pytest.raises(NotEnoughParticipantsError) as exc_info:
        parse(make_result_json([]))

    assert "недостаточно сообщений" in str(exc_info.value).lower()


def test_single_message_raises_not_enough_participants(
    make_message: Any,
    make_result_json: Any,
) -> None:
    payload = make_result_json([make_message(1, text="Единственное")])

    with pytest.raises(NotEnoughParticipantsError) as exc_info:
        parse(payload)

    assert "недостаточно сообщений" in str(exc_info.value).lower()


def test_only_service_messages_are_not_enough(
    make_result_json: Any,
) -> None:
    messages = [
        {
            "id": 1,
            "type": "service",
            "date": "2024-05-01T10:00:00",
            "date_unixtime": "1714557600",
            "actor": ALICE_NAME,
            "actor_id": ALICE_ID,
            "action": "pin_message",
            "text": "закрепила сообщение",
        },
        {
            "id": 2,
            "type": "service",
            "date": "2024-05-01T10:01:00",
            "date_unixtime": "1714557660",
            "actor": BOB_NAME,
            "actor_id": BOB_ID,
            "action": "pin_message",
            "text": "закрепил сообщение",
        },
    ]

    with pytest.raises(NotEnoughParticipantsError) as exc_info:
        parse(make_result_json(messages))

    assert "недостаточно сообщений" in str(exc_info.value).lower()


@pytest.mark.parametrize("messages_count", [2, 3])
def test_monologue_with_single_participant_is_rejected(
    messages_count: int,
    make_message: Any,
    make_result_json: Any,
) -> None:
    messages = [
        make_message(
            message_id,
            sender_id=ALICE_ID,
            sender_name=ALICE_NAME,
            date=f"2024-05-01T10:0{message_id}:00",
            text=f"Сообщение {message_id}",
        )
        for message_id in range(1, messages_count + 1)
    ]

    with pytest.raises(NotEnoughParticipantsError) as exc_info:
        parse(make_result_json(messages))

    assert "двух участников" in str(exc_info.value).lower()
