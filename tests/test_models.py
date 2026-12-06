"""Тесты Pydantic-моделей (этап 1) и тестовых фикстур экспорта.

Реализация ``core.models`` на этом этапе ещё отсутствует, поэтому модуль
ожидаемо падает на импорте — это красная фаза TDD.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from core.models import (
    OverallStats,
    ParsedMessage,
    ParticipantStats,
    ReportConfig,
)

# ---------------------------------------------------------------------------
# Вспомогательные данные
# ---------------------------------------------------------------------------

REPORT_CONFIG_FLAGS = (
    # Категория 1: Базовая активность
    "total_messages",
    "avg_message_length_chars",
    "avg_words_per_message",
    # Категория 2: Время и диалоги
    "words_by_day_and_hour",
    "dialogue_openers",
    # Категория 3: Лексика и текст
    "top_words",
    "top_letters",
    "profanity_and_parasites",
    # Категория 4: Медиа и интерактив
    "media_and_stickers",
)

PARSED_MESSAGE_DATA: dict[str, Any] = {
    "id": 1,
    "date": datetime(2024, 3, 4, 9, 15),
    "from_id": "user1001",
    "from_name": "Алиса",
    "text_content": "Привет!",
    "is_forward": False,
    "is_reply": False,
}


def make_parsed_message(**overrides: Any) -> ParsedMessage:
    data = dict(PARSED_MESSAGE_DATA)
    data.update(overrides)
    return ParsedMessage(**data)


def make_participant(
    user_id: str = "user1001",
    display_name: str = "Алиса",
    *,
    is_requester: bool = True,
) -> ParticipantStats:
    return ParticipantStats(
        user_id=user_id,
        display_name=display_name,
        is_requester=is_requester,
    )


def make_overall_stats(
    participants: list[ParticipantStats] | None = None,
    heatmap_matrix: list[list[int]] | None = None,
) -> OverallStats:
    if participants is None:
        participants = [
            make_participant("user1001", "Алиса", is_requester=True),
            make_participant("user1002", "Боб", is_requester=False),
        ]
    if heatmap_matrix is None:
        heatmap_matrix = [[0] * 24 for _ in range(7)]
    return OverallStats(
        participants=participants,
        heatmap_matrix=heatmap_matrix,
        words_by_weekday={weekday: {"user1001": weekday} for weekday in range(7)},
        words_by_hour={hour: {"user1001": hour} for hour in range(24)},
    )


# ---------------------------------------------------------------------------
# ReportConfig
# ---------------------------------------------------------------------------


def test_report_config_has_exactly_spec_flags() -> None:
    assert set(ReportConfig.model_fields) == set(REPORT_CONFIG_FLAGS)


def test_report_config_all_flags_enabled_by_default() -> None:
    config = ReportConfig()

    actual = {name: getattr(config, name) for name in REPORT_CONFIG_FLAGS}

    assert actual == {name: True for name in REPORT_CONFIG_FLAGS}


@pytest.mark.parametrize("flag", REPORT_CONFIG_FLAGS)
def test_report_config_each_flag_can_be_disabled_independently(flag: str) -> None:
    config = ReportConfig(**{flag: False})

    assert getattr(config, flag) is False
    for other in REPORT_CONFIG_FLAGS:
        if other != flag:
            assert getattr(config, other) is True


def test_report_config_supports_disabling_multiple_flags() -> None:
    config = ReportConfig(
        total_messages=False,
        top_words=False,
        media_and_stickers=False,
    )

    assert config.total_messages is False
    assert config.top_words is False
    assert config.media_and_stickers is False
    assert config.avg_message_length_chars is True
    assert config.profanity_and_parasites is True


# ---------------------------------------------------------------------------
# ParsedMessage
# ---------------------------------------------------------------------------


def test_parsed_message_defaults() -> None:
    message = make_parsed_message()

    assert message.media_type is None
    assert message.links_count == 0
    assert message.words == []
    assert message.char_count == 0


def test_parsed_message_rejects_missing_required_field() -> None:
    for field in PARSED_MESSAGE_DATA:
        data = dict(PARSED_MESSAGE_DATA)
        del data[field]

        with pytest.raises(ValidationError):
            ParsedMessage(**data)


def test_parsed_message_parses_iso_date_string() -> None:
    message = make_parsed_message(date="2024-03-04T09:15:00")

    assert isinstance(message.date, datetime)
    assert message.date == datetime(2024, 3, 4, 9, 15)


def test_parsed_message_accepts_all_optional_values() -> None:
    message = make_parsed_message(
        media_type="photo",
        links_count=2,
        words=["привет", "как", "дела"],
        char_count=17,
    )

    assert message.media_type == "photo"
    assert message.links_count == 2
    assert message.words == ["привет", "как", "дела"]
    assert message.char_count == 17


def test_parsed_message_words_lists_are_not_shared_between_instances() -> None:
    first = make_parsed_message()
    second = make_parsed_message()

    first.words.append("привет")

    assert first.words == ["привет"]
    assert second.words == []


# ---------------------------------------------------------------------------
# ParticipantStats
# ---------------------------------------------------------------------------


def test_participant_stats_defaults() -> None:
    stats = ParticipantStats(user_id="user1001", display_name="Алиса")

    assert stats.is_requester is False

    assert stats.total_messages == 0
    assert stats.total_characters == 0
    assert stats.total_words == 0
    assert stats.avg_chars_per_message == 0.0
    assert stats.avg_words_per_message == 0.0

    assert stats.day_openings_count == 0
    assert stats.conversation_openings_count == 0

    assert stats.top_words == []
    assert stats.top_letters == []
    assert stats.top_profanity == []
    assert stats.profanity_count == 0
    assert stats.profanity_percentage == 0.0

    assert stats.stickers_count == 0
    assert stats.links_count == 0
    assert stats.photos_count == 0
    assert stats.videos_count == 0
    assert stats.voice_count == 0
    assert stats.other_media_count == 0


def test_participant_stats_requires_user_id_and_display_name() -> None:
    for field in ("user_id", "display_name"):
        data = {"user_id": "user1001", "display_name": "Алиса"}
        del data[field]

        with pytest.raises(ValidationError):
            ParticipantStats(**data)


def test_participant_stats_accepts_full_payload() -> None:
    stats = ParticipantStats(
        user_id="user1001",
        display_name="Алиса",
        is_requester=True,
        total_messages=1420,
        total_characters=59640,
        total_words=10224,
        avg_chars_per_message=42.0,
        avg_words_per_message=7.2,
        day_openings_count=45,
        conversation_openings_count=32,
        top_words=[("привет", 120), ("дела", 80)],
        top_letters=[("а", 5000), ("о", 4200)],
        top_profanity=[("слово", 3)],
        profanity_count=143,
        profanity_percentage=1.4,
        stickers_count=120,
        links_count=14,
        photos_count=60,
        videos_count=20,
        voice_count=5,
        other_media_count=0,
    )

    assert stats.is_requester is True
    assert stats.total_messages == 1420
    assert stats.top_words == [("привет", 120), ("дела", 80)]
    assert stats.profanity_percentage == pytest.approx(1.4)
    assert stats.stickers_count == 120


def test_participant_stats_lists_are_not_shared_between_instances() -> None:
    first = ParticipantStats(user_id="user1001", display_name="Алиса")
    second = ParticipantStats(user_id="user1002", display_name="Боб")

    first.top_words.append(("привет", 1))
    first.top_letters.append(("а", 1))
    first.top_profanity.append(("слово", 1))

    assert second.top_words == []
    assert second.top_letters == []
    assert second.top_profanity == []


# ---------------------------------------------------------------------------
# OverallStats
# ---------------------------------------------------------------------------


def test_overall_stats_accepts_two_participants_and_7x24_heatmap() -> None:
    stats = make_overall_stats()

    assert len(stats.participants) == 2
    assert len(stats.heatmap_matrix) == 7
    assert all(len(row) == 24 for row in stats.heatmap_matrix)
    assert len(stats.words_by_weekday) == 7
    assert len(stats.words_by_hour) == 24


def test_overall_stats_preserves_participant_order() -> None:
    stats = make_overall_stats()

    assert [participant.user_id for participant in stats.participants] == [
        "user1001",
        "user1002",
    ]
    assert stats.participants[0].is_requester is True
    assert stats.participants[1].is_requester is False


def test_overall_stats_requires_all_fields() -> None:
    for field in (
        "participants",
        "heatmap_matrix",
        "words_by_weekday",
        "words_by_hour",
    ):
        data: dict[str, Any] = {
            "participants": [
                make_participant("user1001", "Алиса"),
                make_participant("user1002", "Боб", is_requester=False),
            ],
            "heatmap_matrix": [[0] * 24 for _ in range(7)],
            "words_by_weekday": {},
            "words_by_hour": {},
        }
        del data[field]

        with pytest.raises(ValidationError):
            OverallStats(**data)


@pytest.mark.parametrize(
    "participants",
    [
        [],
        [make_participant("user1001", "Алиса")],
        [
            make_participant("user1001", "Алиса"),
            make_participant("user1002", "Боб", is_requester=False),
            make_participant("user1003", "Чарли", is_requester=False),
        ],
    ],
    ids=["zero", "one", "three"],
)
def test_overall_stats_requires_exactly_two_participants(
    participants: list[ParticipantStats],
) -> None:
    with pytest.raises(ValidationError):
        make_overall_stats(participants=participants)


@pytest.mark.parametrize(
    "heatmap_matrix",
    [
        [[0] * 24 for _ in range(6)],
        [[0] * 24 for _ in range(8)],
        [[0] * 23 for _ in range(7)],
        [[0] * 25 for _ in range(7)],
    ],
    ids=["six_rows", "eight_rows", "twenty_three_columns", "twenty_five_columns"],
)
def test_overall_stats_rejects_heatmap_not_7x24(
    heatmap_matrix: list[list[int]],
) -> None:
    with pytest.raises(ValidationError):
        make_overall_stats(heatmap_matrix=heatmap_matrix)


def test_overall_stats_keeps_integer_keys_in_mappings() -> None:
    stats = make_overall_stats()

    assert stats.words_by_weekday[0] == {"user1001": 0}
    assert stats.words_by_weekday[6] == {"user1001": 6}
    assert stats.words_by_hour[0] == {"user1001": 0}
    assert stats.words_by_hour[23] == {"user1001": 23}


# ---------------------------------------------------------------------------
# Фикстуры экспорта Telegram Desktop
# ---------------------------------------------------------------------------


def test_sample_result_json_has_telegram_export_structure(
    sample_result_json: dict[str, Any],
) -> None:
    assert isinstance(sample_result_json, dict)
    assert sample_result_json["name"]
    assert sample_result_json["type"] == "personal_chat"
    assert isinstance(sample_result_json["id"], int)
    assert isinstance(sample_result_json["messages"], list)
    assert len(sample_result_json["messages"]) >= 2

    for message in sample_result_json["messages"]:
        assert isinstance(message["id"], int)
        assert message["type"] in {"message", "service"}
        assert isinstance(message["date"], str)
        datetime.fromisoformat(message["date"])
        assert message["date_unixtime"].isdigit()


def test_sample_result_json_contains_dialogue_of_two_participants(
    sample_result_json: dict[str, Any],
) -> None:
    participant_ids = {
        message["from_id"]
        for message in sample_result_json["messages"]
        if message["type"] == "message" and "from_id" in message
    }

    assert participant_ids == {"user1001", "user1002"}


def test_sample_result_json_contains_service_forward_reply_and_media(
    sample_result_json: dict[str, Any],
) -> None:
    messages = sample_result_json["messages"]

    assert any(message["type"] == "service" for message in messages)
    assert any(message.get("forwarded_from") for message in messages)
    assert any(message.get("reply_to_message_id") for message in messages)

    media_types = {
        message["media_type"] for message in messages if message.get("media_type")
    }
    assert {"photo", "sticker", "voice_message", "video_file"} <= media_types


def test_sample_result_json_contains_plain_and_entity_list_text(
    sample_result_json: dict[str, Any],
) -> None:
    texts = [message.get("text") for message in sample_result_json["messages"]]

    assert any(isinstance(text, str) and text for text in texts)
    assert any(isinstance(text, list) for text in texts)

    list_text = next(text for text in texts if isinstance(text, list))
    assert any(isinstance(part, dict) for part in list_text)


def test_sample_result_json_has_varied_dates_and_times(
    sample_result_json: dict[str, Any],
) -> None:
    dates = [
        datetime.fromisoformat(message["date"])
        for message in sample_result_json["messages"]
    ]

    assert len({date.date() for date in dates}) >= 3
    assert len({date.hour for date in dates}) >= 3
    assert len({date.weekday() for date in dates}) >= 4
    assert any(date.hour < 5 for date in dates)
    assert any(date.hour >= 18 for date in dates)


def test_sample_result_json_bytes_matches_json_object(
    sample_result_json: dict[str, Any],
    sample_result_json_bytes: bytes,
) -> None:
    decoded = json.loads(sample_result_json_bytes.decode("utf-8"))

    assert decoded == sample_result_json


def test_group_result_json_has_more_than_two_participants(
    group_result_json: dict[str, Any],
) -> None:
    messages = group_result_json["messages"]
    counts = Counter(message["from_id"] for message in messages)
    most_active = [user_id for user_id, _ in counts.most_common(2)]

    assert group_result_json["type"] == "private_group"
    assert len(counts) == 3
    assert counts["user1001"] > counts["user1002"] > counts["user1003"]
    assert most_active == ["user1001", "user1002"]


def test_make_message_factory_produces_required_fields(make_message: Any) -> None:
    message = make_message(
        99,
        sender_id="user42",
        sender_name="Тест",
        date="2024-05-01T12:30:00",
        text="Привет",
        reply_to_message_id=1,
    )

    assert message["id"] == 99
    assert message["type"] == "message"
    assert message["from"] == "Тест"
    assert message["from_id"] == "user42"
    assert message["text"] == "Привет"
    assert message["reply_to_message_id"] == 1
    assert message["date_unixtime"] == str(
        int(datetime(2024, 5, 1, 12, 30, tzinfo=timezone.utc).timestamp())
    )


def test_make_result_json_factory_wraps_messages(
    make_result_json: Any,
    make_message: Any,
) -> None:
    messages = [
        make_message(1, text="Первое"),
        make_message(2, text="Второе", sender_id="user1002", sender_name="Боб"),
    ]

    result = make_result_json(
        messages,
        name="Свой чат",
        chat_type="private_group",
        chat_id=42,
    )

    assert result == {
        "name": "Свой чат",
        "type": "private_group",
        "id": 42,
        "messages": messages,
    }
