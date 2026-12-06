"""Тесты аналитического движка бизнес-метрик (этап 4).

Контракт модуля ``core.analyzer``:

- ``ChatAnalyzer().analyze(messages, participants)`` принимает список
  ``ParsedMessage`` (результат парсера) и ровно двух ``ParticipantStats``
  с уникальными ``user_id`` (запросивший отчёт — первым) и возвращает
  ``OverallStats``;
- входные ``ParticipantStats`` не мутируются, результат содержит новые
  объекты с теми же ``user_id``, ``display_name`` и ``is_requester``;
- ``total_words`` считает все слова текста (включая стоп-слова), но не
  учитывает ссылки и текст пересланных сообщений; ``links_count`` также
  не учитывает ссылки из пересланных сообщений;
- средние величины считаются как ``total / total_messages`` и равны ``0.0``
  при отсутствии сообщений;
- «Открытие чата в новый день»: первое сообщение в календарных сутках после
  ``05:00:00`` при паузе не менее 90 минут от предыдущего сообщения чата;
- «Открытие беседы»: сообщение не-реплай после паузы не менее 180 минут;
- первое сообщение чата не может открыть день или беседу: предыдущего
  сообщения для расчёта паузы ещё нет;
- ``heatmap_matrix`` — матрица 7x24 (0 = понедельник ... 6 = воскресенье,
  0...23 — часы) с количеством сообщений;
- ``words_by_weekday`` / ``words_by_hour`` содержат все ключи 0..6 / 0..23,
  внутри — количество слов по каждому ``user_id``;
- медиа-счётчики: photo, video_file, voice_message, sticker и прочие медиа,
  а также ссылки из ``links_count``;
- сообщения сортируются по дате, исходный список и объекты не изменяются.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Sequence

import pytest

from core.analyzer import ChatAnalyzer
from core.models import OverallStats, ParsedMessage, ParticipantStats
from core.parser import TelegramParser

ALICE_ID = "user1001"
ALICE_NAME = "Алиса"
BOB_ID = "user1002"
BOB_NAME = "Боб"


def make_participants() -> list[ParticipantStats]:
    """Участники в порядке парсера: запросивший отчёт — первым."""
    return [
        ParticipantStats(
            user_id=ALICE_ID,
            display_name=ALICE_NAME,
            is_requester=True,
        ),
        ParticipantStats(user_id=BOB_ID, display_name=BOB_NAME),
    ]


def message(
    message_id: int,
    date: datetime,
    *,
    text: str = "",
    sender_id: str = ALICE_ID,
    sender_name: str = ALICE_NAME,
    media_type: str | None = None,
    links_count: int = 0,
    is_reply: bool = False,
    is_forward: bool = False,
) -> ParsedMessage:
    """Собирает валидированное сообщение для тестов аналитика."""
    return ParsedMessage(
        id=message_id,
        date=date,
        from_id=sender_id,
        from_name=sender_name,
        text_content=text,
        is_forward=is_forward,
        is_reply=is_reply,
        media_type=media_type,
        links_count=links_count,
        char_count=len(text),
    )


def bob_message(
    message_id: int,
    date: datetime,
    **kwargs: object,
) -> ParsedMessage:
    return message(
        message_id,
        date,
        sender_id=BOB_ID,
        sender_name=BOB_NAME,
        **kwargs,  # type: ignore[arg-type]
    )


def analyze(
    messages: Sequence[ParsedMessage],
    participants: list[ParticipantStats] | None = None,
) -> OverallStats:
    """Удобная обёртка над публичным API аналитика."""
    return ChatAnalyzer().analyze(
        list(messages),
        make_participants() if participants is None else participants,
    )


def stats_for(result: OverallStats, user_id: str) -> ParticipantStats:
    for participant in result.participants:
        if participant.user_id == user_id:
            return participant
    raise AssertionError(f"Участник {user_id} отсутствует в результате")


MONDAY_0900 = datetime(2024, 3, 4, 9, 0)


# ---------------------------------------------------------------------------
# Структура результата и сохранение участников
# ---------------------------------------------------------------------------


def test_analyze_returns_overall_stats() -> None:
    result = analyze([message(1, MONDAY_0900, text="Привет")])

    assert isinstance(result, OverallStats)


def test_analyze_preserves_participant_order_and_requester_flag() -> None:
    result = analyze([message(1, MONDAY_0900, text="Привет")])

    assert [participant.user_id for participant in result.participants] == [
        ALICE_ID,
        BOB_ID,
    ]
    assert result.participants[0].is_requester is True
    assert result.participants[1].is_requester is False


def test_analyze_preserves_display_names() -> None:
    result = analyze([message(1, MONDAY_0900, text="Привет")])

    assert [participant.display_name for participant in result.participants] == [
        ALICE_NAME,
        BOB_NAME,
    ]


def test_analyze_does_not_mutate_input_participants() -> None:
    participants = make_participants()
    participants[0].total_messages = 99
    participants[0].total_characters = 999
    participants[0].total_words = 777

    result = analyze(
        [message(1, MONDAY_0900, text="Привет")],
        participants,
    )

    assert participants[0].total_messages == 99
    assert participants[0].total_characters == 999
    assert participants[0].total_words == 777
    assert stats_for(result, ALICE_ID).total_messages == 1
    assert stats_for(result, ALICE_ID).total_words == 1


# ---------------------------------------------------------------------------
# Базовая активность: сообщения, символы, слова
# ---------------------------------------------------------------------------


def test_counts_messages_characters_and_words_per_participant() -> None:
    messages = [
        message(1, MONDAY_0900, text="Привет мир"),
        bob_message(2, MONDAY_0900 + timedelta(minutes=5), text="Как дела у тебя"),
        message(3, MONDAY_0900 + timedelta(minutes=6), text="Хорошо"),
    ]

    result = analyze(messages)

    alice = stats_for(result, ALICE_ID)
    bob = stats_for(result, BOB_ID)
    assert alice.total_messages == 2
    assert alice.total_characters == len("Привет мир") + len("Хорошо")
    # Стоп-слова не вычитаются из общего числа написанных слов.
    assert alice.total_words == 3
    assert bob.total_messages == 1
    assert bob.total_characters == len("Как дела у тебя")
    assert bob.total_words == 4


def test_average_chars_and_words_per_message() -> None:
    messages = [
        message(1, MONDAY_0900, text="Привет мир"),
        message(2, MONDAY_0900 + timedelta(minutes=1), text="Ок"),
        bob_message(3, MONDAY_0900 + timedelta(minutes=2), text="раз два три"),
    ]

    result = analyze(messages)

    alice = stats_for(result, ALICE_ID)
    bob = stats_for(result, BOB_ID)
    assert alice.avg_chars_per_message == pytest.approx(
        (len("Привет мир") + len("Ок")) / 2
    )
    assert alice.avg_words_per_message == pytest.approx(3 / 2)
    assert bob.avg_chars_per_message == pytest.approx(len("раз два три"))
    assert bob.avg_words_per_message == pytest.approx(3.0)


def test_links_are_not_counted_as_words() -> None:
    messages = [
        message(1, MONDAY_0900, text="Смотри https://example.com тут"),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).total_words == 2


def test_forwarded_message_text_does_not_add_words() -> None:
    messages = [
        message(1, MONDAY_0900, text="Привет"),
        message(
            2,
            MONDAY_0900 + timedelta(minutes=1),
            text="Чужой текст",
            is_forward=True,
        ),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).total_words == 1


def test_empty_dialogue_returns_zero_stats() -> None:
    result = analyze([])

    for participant in result.participants:
        assert participant.total_messages == 0
        assert participant.total_characters == 0
        assert participant.total_words == 0
        assert participant.avg_chars_per_message == 0.0
        assert participant.avg_words_per_message == 0.0

    assert all(value == 0 for row in result.heatmap_matrix for value in row)


def test_participant_without_messages_has_zero_averages() -> None:
    result = analyze([message(1, MONDAY_0900, text="Привет")])

    bob = stats_for(result, BOB_ID)
    assert bob.total_messages == 0
    assert bob.avg_chars_per_message == 0.0
    assert bob.avg_words_per_message == 0.0


# ---------------------------------------------------------------------------
# Открытие чата в новый день
# ---------------------------------------------------------------------------


def test_day_opening_counts_first_message_after_five() -> None:
    # Первое сообщение дня до 05:00, второе — после, с паузой 2 часа.
    messages = [
        message(1, datetime(2024, 3, 4, 4, 0), text="Ещё ночь"),
        bob_message(2, datetime(2024, 3, 4, 6, 0), text="Доброе утро"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).day_openings_count == 1
    assert stats_for(result, ALICE_ID).day_openings_count == 0


@pytest.mark.parametrize(
    ("gap", "expected"),
    [
        (timedelta(minutes=90), 1),
        (timedelta(minutes=89, seconds=59), 0),
        (timedelta(minutes=89), 0),
        (timedelta(hours=2), 1),
    ],
)
def test_day_opening_pause_boundary(gap: timedelta, expected: int) -> None:
    start = datetime(2024, 3, 4, 4, 0)
    messages = [
        message(1, start, text="Ещё ночь"),
        bob_message(2, start + gap, text="Утро"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).day_openings_count == expected


@pytest.mark.parametrize(
    ("opening_time", "expected"),
    [
        (datetime(2024, 3, 4, 4, 59, 59), 0),
        (datetime(2024, 3, 4, 5, 0, 0), 1),
        (datetime(2024, 3, 4, 5, 0, 1), 1),
        (datetime(2024, 3, 4, 6, 30, 0), 1),
    ],
)
def test_day_opening_starts_at_five(
    opening_time: datetime,
    expected: int,
) -> None:
    previous = datetime(2024, 3, 4, 2, 0)
    messages = [
        message(1, previous, text="Ночь"),
        bob_message(2, opening_time, text="Утро"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).day_openings_count == expected


def test_day_opening_after_night_break() -> None:
    messages = [
        message(1, datetime(2024, 3, 4, 23, 30), text="Спокойной ночи"),
        bob_message(2, datetime(2024, 3, 5, 9, 0), text="Привет"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).day_openings_count == 1


def test_only_first_message_after_five_can_open_the_day() -> None:
    messages = [
        message(1, datetime(2024, 3, 4, 4, 0), text="Ночь"),
        bob_message(2, datetime(2024, 3, 4, 6, 0), text="Первое утро"),
        # Пауза 2 часа достаточная, но это уже не первое сообщение после 05:00.
        message(3, datetime(2024, 3, 4, 8, 0), text="Позже утром"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).day_openings_count == 1
    assert stats_for(result, ALICE_ID).day_openings_count == 0


def test_failed_first_candidate_blocks_day_opening_for_that_day() -> None:
    messages = [
        bob_message(1, datetime(2024, 3, 4, 4, 50), text="Ночь"),
        # Первое сообщение после 05:00, но пауза всего 20 минут.
        message(2, datetime(2024, 3, 4, 5, 10), text="Утро"),
        # Пауза 2 часа 20 минут, но день уже «открыт» неудачным кандидатом.
        bob_message(3, datetime(2024, 3, 4, 7, 30), text="Позже"),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).day_openings_count == 0
    assert stats_for(result, BOB_ID).day_openings_count == 0


def test_day_openings_are_counted_per_calendar_day() -> None:
    messages = [
        message(1, datetime(2024, 3, 4, 4, 0), text="Ночь"),
        bob_message(2, datetime(2024, 3, 4, 6, 0), text="Понедельник"),
        message(3, datetime(2024, 3, 5, 6, 0), text="Вторник"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).day_openings_count == 1
    assert stats_for(result, ALICE_ID).day_openings_count == 1


# ---------------------------------------------------------------------------
# Открытие беседы
# ---------------------------------------------------------------------------


def test_conversation_opening_after_three_hours() -> None:
    messages = [
        message(1, MONDAY_0900, text="Привет"),
        bob_message(2, MONDAY_0900 + timedelta(minutes=180), text="Снова привет"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).conversation_openings_count == 1
    assert stats_for(result, ALICE_ID).conversation_openings_count == 0


@pytest.mark.parametrize(
    ("gap", "expected"),
    [
        (timedelta(minutes=180), 1),
        (timedelta(minutes=179, seconds=59), 0),
        (timedelta(minutes=179), 0),
        (timedelta(hours=5), 1),
    ],
)
def test_conversation_opening_pause_boundary(
    gap: timedelta,
    expected: int,
) -> None:
    start = MONDAY_0900
    messages = [
        message(1, start, text="Привет"),
        bob_message(2, start + gap, text="Снова привет"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).conversation_openings_count == expected


def test_reply_does_not_open_conversation() -> None:
    messages = [
        message(1, MONDAY_0900, text="Привет"),
        bob_message(
            2,
            MONDAY_0900 + timedelta(minutes=200),
            text="Ответ",
            is_reply=True,
        ),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).conversation_openings_count == 0


def test_conversation_openings_are_attributed_to_sender() -> None:
    messages = [
        message(1, MONDAY_0900, text="Привет"),
        bob_message(2, MONDAY_0900 + timedelta(minutes=180), text="Привет"),
        message(3, MONDAY_0900 + timedelta(minutes=390), text="Привет"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).conversation_openings_count == 1
    assert stats_for(result, ALICE_ID).conversation_openings_count == 1


def test_long_night_pause_opens_both_day_and_conversation() -> None:
    messages = [
        message(1, datetime(2024, 3, 4, 23, 0), text="Спокойной ночи"),
        bob_message(2, datetime(2024, 3, 5, 6, 0), text="Доброе утро"),
    ]

    result = analyze(messages)

    bob = stats_for(result, BOB_ID)
    assert bob.day_openings_count == 1
    assert bob.conversation_openings_count == 1


# ---------------------------------------------------------------------------
# Тепловая карта 7x24 и слова по дням/часам
# ---------------------------------------------------------------------------


def test_heatmap_is_7x24_and_zero_on_empty_dialogue() -> None:
    result = analyze([])

    assert len(result.heatmap_matrix) == 7
    assert all(len(row) == 24 for row in result.heatmap_matrix)
    assert sum(sum(row) for row in result.heatmap_matrix) == 0


def test_heatmap_counts_messages_by_weekday_and_hour() -> None:
    # 2024-03-04 — понедельник, 2024-03-10 — воскресенье.
    messages = [
        message(1, datetime(2024, 3, 4, 9, 15)),
        bob_message(2, datetime(2024, 3, 4, 9, 45)),
        message(3, datetime(2024, 3, 4, 23, 5)),
        bob_message(4, datetime(2024, 3, 10, 0, 0)),
    ]

    heatmap = analyze(messages).heatmap_matrix

    assert heatmap[0][9] == 2
    assert heatmap[0][23] == 1
    assert heatmap[6][0] == 1
    assert sum(sum(row) for row in heatmap) == 4


def test_heatmap_row_matches_weekday() -> None:
    messages = [
        message(1, datetime(2024, 3, 6, 12, 0)),  # среда
        message(2, datetime(2024, 3, 7, 12, 0)),  # четверг
    ]

    heatmap = analyze(messages).heatmap_matrix

    assert heatmap[2][12] == 1
    assert heatmap[3][12] == 1


def test_words_by_weekday_and_hour_have_all_keys_for_both_users() -> None:
    result = analyze([])

    assert set(result.words_by_weekday) == set(range(7))
    assert set(result.words_by_hour) == set(range(24))
    for user_id in (ALICE_ID, BOB_ID):
        for weekday in result.words_by_weekday.values():
            assert weekday[user_id] == 0
        for hour in result.words_by_hour.values():
            assert hour[user_id] == 0


def test_words_by_weekday_and_hour_count_words_per_participant() -> None:
    messages = [
        message(1, datetime(2024, 3, 4, 9, 15), text="привет мир"),
        bob_message(2, datetime(2024, 3, 4, 9, 45), text="как дела"),
        message(3, datetime(2024, 3, 5, 10, 0), text="один"),
    ]

    result = analyze(messages)

    assert result.words_by_weekday[0][ALICE_ID] == 2
    assert result.words_by_weekday[0][BOB_ID] == 2
    assert result.words_by_weekday[1][ALICE_ID] == 1
    assert result.words_by_weekday[1][BOB_ID] == 0
    assert result.words_by_hour[9][ALICE_ID] == 2
    assert result.words_by_hour[9][BOB_ID] == 2
    assert result.words_by_hour[10][ALICE_ID] == 1


# ---------------------------------------------------------------------------
# Медиа и ссылки
# ---------------------------------------------------------------------------


def test_media_counters_are_grouped_per_participant() -> None:
    messages = [
        message(1, MONDAY_0900, media_type="photo"),
        message(2, MONDAY_0900, media_type="sticker"),
        bob_message(3, MONDAY_0900, media_type="video_file"),
        bob_message(4, MONDAY_0900, media_type="voice_message"),
        message(5, MONDAY_0900, media_type="file"),
        message(6, MONDAY_0900, media_type="audio_file"),
        message(7, MONDAY_0900, text="Обычное сообщение"),
    ]

    result = analyze(messages)

    alice = stats_for(result, ALICE_ID)
    bob = stats_for(result, BOB_ID)
    assert alice.total_messages == 5
    assert alice.photos_count == 1
    assert alice.stickers_count == 1
    assert alice.videos_count == 0
    assert alice.voice_count == 0
    assert alice.other_media_count == 2
    assert bob.photos_count == 0
    assert bob.stickers_count == 0
    assert bob.videos_count == 1
    assert bob.voice_count == 1
    assert bob.other_media_count == 0


def test_sticker_is_not_counted_as_other_media() -> None:
    result = analyze([message(1, MONDAY_0900, media_type="sticker")])

    alice = stats_for(result, ALICE_ID)
    assert alice.stickers_count == 1
    assert alice.other_media_count == 0


def test_links_are_counted_per_participant() -> None:
    messages = [
        message(1, MONDAY_0900, text="Ссылки", links_count=2),
        bob_message(2, MONDAY_0900, text="Ссылка", links_count=1),
        message(3, MONDAY_0900, text="Без ссылок"),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).links_count == 2
    assert stats_for(result, BOB_ID).links_count == 1


# ---------------------------------------------------------------------------
# Совместимость с результатом парсера
# ---------------------------------------------------------------------------


def test_analyzer_accepts_parser_output(
    sample_result_json_bytes: bytes,
) -> None:
    parsed = TelegramParser().parse(sample_result_json_bytes)

    result = ChatAnalyzer().analyze(parsed.messages, parsed.participants)

    assert isinstance(result, OverallStats)
    assert [participant.user_id for participant in result.participants] == [
        participant.user_id for participant in parsed.participants
    ]
    assert sum(sum(row) for row in result.heatmap_matrix) == len(parsed.messages)


# ---------------------------------------------------------------------------
# Лексика: топ слов, букв и обсценной лексики
# ---------------------------------------------------------------------------


def test_top_words_are_lemmatized_sorted_and_counted_per_participant() -> None:
    messages = [
        message(1, MONDAY_0900, text="машины машины коты"),
        bob_message(2, MONDAY_0900, text="коты коты собака"),
    ]

    result = analyze(messages)

    alice = stats_for(result, ALICE_ID)
    bob = stats_for(result, BOB_ID)
    assert alice.top_words[:2] == [("машина", 2), ("кот", 1)]
    assert bob.top_words[:2] == [("кот", 2), ("собака", 1)]


def test_top_words_exclude_stop_words() -> None:
    result = analyze([message(1, MONDAY_0900, text="и в не машины")])

    assert stats_for(result, ALICE_ID).top_words == [("машина", 1)]


def test_top_words_ignore_links_and_forwarded_messages() -> None:
    messages = [
        message(1, MONDAY_0900, text="машины https://example.com"),
        message(2, MONDAY_0900, text="коты", is_forward=True),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).top_words == [("машина", 1)]


def test_top_letters_are_counted_per_participant() -> None:
    messages = [
        message(1, MONDAY_0900, text="аааб"),
        bob_message(2, MONDAY_0900, text="бб"),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).top_letters == [("а", 3), ("б", 1)]
    assert stats_for(result, BOB_ID).top_letters == [("б", 2)]


def test_profanity_count_and_percentage_are_computed() -> None:
    messages = [
        message(1, MONDAY_0900, text="хуй хуй привет"),
        bob_message(2, MONDAY_0900, text="привет"),
    ]

    result = analyze(messages)

    alice = stats_for(result, ALICE_ID)
    bob = stats_for(result, BOB_ID)
    assert alice.profanity_count == 2
    assert alice.profanity_percentage == pytest.approx(2 / 3 * 100)
    assert alice.top_profanity == [("хуй", 2)]
    assert bob.profanity_count == 0
    assert bob.profanity_percentage == 0.0
    assert bob.top_profanity == []


def test_profanity_is_not_counted_in_forwarded_messages() -> None:
    result = analyze(
        [
            message(1, MONDAY_0900, text="привет"),
            message(2, MONDAY_0900, text="хуй", is_forward=True),
        ]
    )

    alice = stats_for(result, ALICE_ID)
    assert alice.total_words == 1
    assert alice.profanity_count == 0
    assert alice.profanity_percentage == 0.0


# ---------------------------------------------------------------------------
# Порядок сообщений, границы и повторные открытия
# ---------------------------------------------------------------------------


def test_analyzer_sorts_messages_before_calculating_metrics() -> None:
    messages = [
        bob_message(3, MONDAY_0900 + timedelta(minutes=200), text="Снова привет"),
        message(2, MONDAY_0900 + timedelta(minutes=10), text="Как дела"),
        message(1, MONDAY_0900, text="Привет"),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).total_messages == 2
    assert stats_for(result, BOB_ID).total_messages == 1
    assert stats_for(result, BOB_ID).conversation_openings_count == 1
    assert result.heatmap_matrix[0][9] == 2
    assert result.heatmap_matrix[0][12] == 1


def test_analyzer_does_not_reorder_or_mutate_input_messages() -> None:
    messages = [
        bob_message(2, MONDAY_0900 + timedelta(minutes=5), text="Второй"),
        message(1, MONDAY_0900, text="Первый"),
    ]
    original_ids = [item.id for item in messages]

    analyze(messages)

    assert [item.id for item in messages] == original_ids
    assert messages[0].from_id == BOB_ID
    assert messages[1].from_id == ALICE_ID


def test_analyzer_accepts_tuples() -> None:
    result = ChatAnalyzer().analyze(
        (message(1, MONDAY_0900, text="Привет"),),
        tuple(make_participants()),
    )

    assert stats_for(result, ALICE_ID).total_messages == 1


def test_first_message_of_chat_is_not_an_opening() -> None:
    result = analyze([message(1, datetime(2024, 3, 4, 6, 0), text="Привет")])

    alice = stats_for(result, ALICE_ID)
    assert alice.day_openings_count == 0
    assert alice.conversation_openings_count == 0


def test_day_opening_pause_is_measured_across_midnight() -> None:
    messages = [
        bob_message(1, datetime(2024, 3, 3, 23, 30), text="Ночь"),
        message(2, datetime(2024, 3, 4, 5, 0), text="Утро"),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).day_openings_count == 1
    assert stats_for(result, BOB_ID).day_openings_count == 0


def test_day_opening_pause_is_measured_regardless_of_sender() -> None:
    messages = [
        bob_message(1, datetime(2024, 3, 4, 3, 30), text="Ночь"),
        message(2, datetime(2024, 3, 4, 5, 0), text="Утро"),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).day_openings_count == 1


def test_same_participant_can_open_multiple_days() -> None:
    messages = [
        message(1, datetime(2024, 3, 4, 4, 0), text="Ночь"),
        bob_message(2, datetime(2024, 3, 4, 6, 0), text="Утро"),
        bob_message(3, datetime(2024, 3, 5, 4, 0), text="Ночь"),
        bob_message(4, datetime(2024, 3, 5, 6, 0), text="Утро"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).day_openings_count == 2


def test_reply_after_long_pause_does_not_prevent_next_opening() -> None:
    messages = [
        message(1, MONDAY_0900, text="Привет"),
        bob_message(
            2,
            MONDAY_0900 + timedelta(minutes=200),
            text="Ответ",
            is_reply=True,
        ),
        message(3, MONDAY_0900 + timedelta(minutes=400), text="Новое"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).conversation_openings_count == 0
    assert stats_for(result, ALICE_ID).conversation_openings_count == 1


def test_short_pause_after_reply_does_not_open_conversation() -> None:
    messages = [
        message(1, MONDAY_0900, text="Привет"),
        bob_message(
            2,
            MONDAY_0900 + timedelta(minutes=200),
            text="Ответ",
            is_reply=True,
        ),
        message(3, MONDAY_0900 + timedelta(minutes=250), text="Ещё"),
    ]

    result = analyze(messages)

    assert stats_for(result, BOB_ID).conversation_openings_count == 0
    assert stats_for(result, ALICE_ID).conversation_openings_count == 0


# ---------------------------------------------------------------------------
# Тепловая карта: все дни недели и граничные часы
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("weekday", range(7))
def test_heatmap_has_distinct_row_for_each_weekday(weekday: int) -> None:
    date = datetime(2024, 3, 4, 12, 0) + timedelta(days=weekday)

    result = analyze([message(1, date)])

    assert result.heatmap_matrix[weekday][12] == 1
    assert sum(sum(row) for row in result.heatmap_matrix) == 1


@pytest.mark.parametrize("hour", [0, 1, 12, 23])
def test_heatmap_supports_day_hour_boundaries(hour: int) -> None:
    result = analyze([message(1, datetime(2024, 3, 4, hour, 0))])

    assert result.heatmap_matrix[0][hour] == 1


def test_heatmap_counts_media_and_forwarded_messages_as_activity() -> None:
    messages = [
        message(1, MONDAY_0900, media_type="photo"),
        message(2, MONDAY_0900, text="Форвард", is_forward=True),
    ]

    result = analyze(messages)

    assert result.heatmap_matrix[0][9] == 2


def test_words_by_weekday_and_hour_ignore_links_and_forwarded_text() -> None:
    messages = [
        message(1, datetime(2024, 3, 4, 9, 0), text="привет https://example.com"),
        message(2, datetime(2024, 3, 4, 9, 0), text="форвард", is_forward=True),
    ]

    result = analyze(messages)

    assert result.words_by_weekday[0][ALICE_ID] == 1
    assert result.words_by_hour[9][ALICE_ID] == 1


# ---------------------------------------------------------------------------
# Медиа, символы и лексические границы
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("media_type", "field"),
    [
        ("photo", "photos_count"),
        ("sticker", "stickers_count"),
        ("video_file", "videos_count"),
        ("voice_message", "voice_count"),
        ("file", "other_media_count"),
        ("audio_file", "other_media_count"),
        ("animation", "other_media_count"),
    ],
)
def test_media_type_increments_only_its_counter(
    media_type: str,
    field: str,
) -> None:
    result = analyze([message(1, MONDAY_0900, media_type=media_type)])

    alice = stats_for(result, ALICE_ID)
    counters = {
        "photos_count": alice.photos_count,
        "stickers_count": alice.stickers_count,
        "videos_count": alice.videos_count,
        "voice_count": alice.voice_count,
        "other_media_count": alice.other_media_count,
    }
    assert counters[field] == 1
    assert sum(counters.values()) == 1


def test_total_characters_uses_precomputed_char_count() -> None:
    single = message(1, MONDAY_0900, text="Текст")
    single.char_count = 42

    result = analyze([single])

    alice = stats_for(result, ALICE_ID)
    assert alice.total_characters == 42
    assert alice.avg_chars_per_message == pytest.approx(42.0)


def test_empty_message_text_has_zero_average_lengths() -> None:
    result = analyze([message(1, MONDAY_0900, text="")])

    alice = stats_for(result, ALICE_ID)
    assert alice.total_messages == 1
    assert alice.avg_chars_per_message == 0.0
    assert alice.avg_words_per_message == 0.0


def test_top_letters_ignore_digits_and_punctuation() -> None:
    result = analyze([message(1, MONDAY_0900, text="a1 b2! в3")])

    assert stats_for(result, ALICE_ID).top_letters == [
        ("a", 1),
        ("b", 1),
        ("в", 1),
    ]


def test_profanity_percentage_is_zero_without_words() -> None:
    result = analyze([message(1, MONDAY_0900, text="")])

    alice = stats_for(result, ALICE_ID)
    assert alice.profanity_count == 0
    assert alice.profanity_percentage == 0.0


# ---------------------------------------------------------------------------
# Ошибки контракта и переиспользование анализатора
# ---------------------------------------------------------------------------


def test_links_in_forwarded_messages_are_not_attributed_to_sender() -> None:
    messages = [
        message(
            1,
            MONDAY_0900,
            text="https://example.com",
            links_count=1,
            is_forward=True,
        ),
        message(2, MONDAY_0900, text="https://example.org", links_count=1),
    ]

    result = analyze(messages)

    assert stats_for(result, ALICE_ID).links_count == 1


@pytest.mark.parametrize("count", [0, 1, 3])
def test_analyze_requires_exactly_two_participants(count: int) -> None:
    participants = [
        ParticipantStats(user_id=f"user{index}", display_name=f"Участник {index}")
        for index in range(count)
    ]

    with pytest.raises(ValueError):
        ChatAnalyzer().analyze([message(1, MONDAY_0900, text="Привет")], participants)


def test_analyze_rejects_duplicate_participant_ids() -> None:
    participants = [
        ParticipantStats(
            user_id=ALICE_ID,
            display_name=ALICE_NAME,
            is_requester=True,
        ),
        ParticipantStats(user_id=ALICE_ID, display_name="Дубль"),
    ]

    with pytest.raises(ValueError):
        ChatAnalyzer().analyze([message(1, MONDAY_0900, text="Привет")], participants)


def test_analyzer_reuse_does_not_leak_stats_between_runs() -> None:
    analyzer = ChatAnalyzer()
    participants = make_participants()

    first = analyzer.analyze([message(1, MONDAY_0900, text="Привет")], participants)
    second = analyzer.analyze([message(2, MONDAY_0900, text="Пока")], participants)

    assert stats_for(first, ALICE_ID).total_messages == 1
    assert stats_for(second, ALICE_ID).total_messages == 1
    assert stats_for(second, BOB_ID).total_messages == 0
    assert stats_for(second, ALICE_ID).total_words == 1
