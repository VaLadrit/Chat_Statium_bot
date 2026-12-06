"""Тесты форматирования текстового отчёта (этап 6).

Контракт модуля ``core.formatter`` (фиксируется тестами, реализации пока нет):

- ``ChatFormatter()`` — форматтер текстового отчёта;
- ``ChatFormatter.format(stats, config)`` принимает ``OverallStats`` и
  ``ReportConfig`` и возвращает непустую строку;
- ``ChatFormatter.split(text, limit=4000)`` режет длинный текст на части не
  длиннее ``limit`` символов, не теряя и не дублируя символы
  (``"".join(chunks) == text``); по возможности разрез делается по переводу
  строки; пустой текст превращается в пустой список; ``limit <= 0`` —
  ``ValueError``;
- ``ChatFormatter.format_chunks(stats, config, limit=4000)`` возвращает готовые
  части отчёта (по умолчанию не длиннее 4000 символов);
- участник с ``is_requester == True`` всегда идёт первым (и в заголовке, и в
  блоке статистики) и помечается ``(Вы)``; если запросившего нет, сохраняется
  исходный порядок;
- блоки и строки отчёта включаются строго по флагам ``ReportConfig``:
  базовая активность, слова по дням/часам, открытия, топ слов, топ букв,
  мат и медиа;
- числа форматируются как в образце SPEC: тысячи через запятую, средняя длина
  сообщения — целое число символов, среднее число слов и процент мата — один
  знак после точки;
- при отсутствии мата выводится ``0.0% (топ: нет)``, при отсутствии топ-слов
  или букв — ``нет``;
- в тексте отчёта нет эмодзи (проверяется регулярным выражением по диапазонам
  эмодзи);
- форматтер не мутирует входные ``OverallStats`` и ``ReportConfig``.

Текст может содержать HTML-разметку (SPEC допускает HTML/MarkdownV2), поэтому
проверки содержимого выполняются по «видимому» тексту без HTML-тегов.

На этапе Red реализации ``core.formatter`` ещё нет, поэтому модуль ожидаемо
падает уже на импорте.
"""

from __future__ import annotations

import html
import re

import pytest

from core.formatter import ChatFormatter, balance_html_chunks
from core.models import OverallStats, ParticipantStats, ReportConfig

ALICE_ID = "user1001"
ALICE_NAME = "Алиса"
BOB_ID = "user1002"
BOB_NAME = "Боб"

WEEKDAY_LABELS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")

# Диапазоны, покрывающие подавляющее большинство эмодзи и их модификаторов.
EMOJI_PATTERN = re.compile(
    "["
    "\U0001f000-\U0001faff"
    "\u00a9\u00ae\u2122\u2139"
    "\u2194-\u2199\u21a9-\u21aa"
    "\u231a-\u231b\u2328\u23cf\u23e9-\u23f3\u23f8-\u23fa"
    "\u24c2\u25aa-\u25ab\u25b6\u25c0\u25fb-\u25fe"
    "\u2600-\u27bf"
    "\u2934-\u2935\u2b05-\u2b07\u2b1b-\u2b1c\u2b50\u2b55"
    "\u3030\u303d\u3297\u3299\ufe0f"
    "]"
)

HTML_TAG_PATTERN = re.compile(r"</?[a-zA-Z][^>]*>")


def visible(text: str) -> str:
    """Убирает HTML-теги и раскрывает сущности для проверки видимого текста."""
    return html.unescape(HTML_TAG_PATTERN.sub("", text))


def assert_no_emoji(text: str) -> None:
    match = EMOJI_PATTERN.search(text)
    assert match is None, f"В отчёте найдено эмодзи: {match.group(0)!r}"


def _participant(
    *,
    user_id: str,
    display_name: str,
    is_requester: bool,
    total_messages: int,
    total_characters: int,
    total_words: int,
    day_openings_count: int,
    conversation_openings_count: int,
    top_words: list[tuple[str, int]],
    top_letters: list[tuple[str, int]],
    top_profanity: list[tuple[str, int]],
    profanity_percentage: float,
    stickers_count: int,
    links_count: int,
    photos_count: int,
    videos_count: int,
    voice_count: int,
    other_media_count: int,
) -> ParticipantStats:
    """Собирает статистику участника, вычисляя средние из суммарных значений."""
    avg_chars = total_characters / total_messages if total_messages else 0.0
    avg_words = total_words / total_messages if total_messages else 0.0
    return ParticipantStats(
        user_id=user_id,
        display_name=display_name,
        is_requester=is_requester,
        total_messages=total_messages,
        total_characters=total_characters,
        total_words=total_words,
        avg_chars_per_message=avg_chars,
        avg_words_per_message=avg_words,
        day_openings_count=day_openings_count,
        conversation_openings_count=conversation_openings_count,
        top_words=list(top_words),
        top_letters=list(top_letters),
        top_profanity=list(top_profanity),
        profanity_count=sum(count for _, count in top_profanity),
        profanity_percentage=profanity_percentage,
        stickers_count=stickers_count,
        links_count=links_count,
        photos_count=photos_count,
        videos_count=videos_count,
        voice_count=voice_count,
        other_media_count=other_media_count,
    )


def make_stats(
    *,
    alice_name: str = ALICE_NAME,
    bob_name: str = BOB_NAME,
    alice_top_words: list[tuple[str, int]] | None = None,
    bob_top_words: list[tuple[str, int]] | None = None,
    alice_top_letters: list[tuple[str, int]] | None = None,
    bob_top_letters: list[tuple[str, int]] | None = None,
    alice_top_profanity: list[tuple[str, int]] | None = None,
    alice_profanity_percentage: float = 1.4,
    alice_media: tuple[int, int, int, int] = (50, 20, 10, 5),
    alice_stickers: int = 120,
    alice_links: int = 14,
    bob_media: tuple[int, int, int, int] = (30, 10, 5, 5),
    bob_stickers: int = 80,
    bob_links: int = 7,
    alice_requester: bool = True,
) -> OverallStats:
    """Собирает ``OverallStats`` с показателями из образца SPEC.

    У Алисы 1 420 сообщений и 10 224 слова (средние 42 симв. и 7.2 слова),
    медиа: 50 фото + 20 видео + 10 голосовых + 5 прочих = 85.
    У Боба 1 180 сообщений и 8 496 слов, медиа: 30 + 10 + 5 + 5 = 50.
    """
    if alice_top_words is None:
        alice_top_words = [("привет", 60), ("мир", 40)]
    if bob_top_words is None:
        bob_top_words = [("привет", 30), ("дела", 50)]
    if alice_top_letters is None:
        alice_top_letters = [("п", 100), ("р", 50)]
    if bob_top_letters is None:
        bob_top_letters = [("д", 30), ("а", 20)]
    if alice_top_profanity is None:
        alice_top_profanity = [("бля", 2)]

    alice_photos, alice_videos, alice_voice, alice_other = alice_media
    bob_photos, bob_videos, bob_voice, bob_other = bob_media

    alice = _participant(
        user_id=ALICE_ID,
        display_name=alice_name,
        is_requester=alice_requester,
        total_messages=1420,
        total_characters=59640,
        total_words=10224,
        day_openings_count=45,
        conversation_openings_count=32,
        top_words=alice_top_words,
        top_letters=alice_top_letters,
        top_profanity=alice_top_profanity,
        profanity_percentage=alice_profanity_percentage,
        stickers_count=alice_stickers,
        links_count=alice_links,
        photos_count=alice_photos,
        videos_count=alice_videos,
        voice_count=alice_voice,
        other_media_count=alice_other,
    )
    bob = _participant(
        user_id=BOB_ID,
        display_name=bob_name,
        is_requester=not alice_requester,
        total_messages=1180,
        total_characters=49560,
        total_words=8496,
        day_openings_count=30,
        conversation_openings_count=20,
        top_words=bob_top_words,
        top_letters=bob_top_letters,
        top_profanity=[],
        profanity_percentage=0.0,
        stickers_count=bob_stickers,
        links_count=bob_links,
        photos_count=bob_photos,
        videos_count=bob_videos,
        voice_count=bob_voice,
        other_media_count=bob_other,
    )

    words_by_weekday = {
        weekday: {ALICE_ID: 0, BOB_ID: 0} for weekday in range(7)
    }
    words_by_weekday[0] = {ALICE_ID: 3, BOB_ID: 1}
    words_by_hour = {hour: {ALICE_ID: 0, BOB_ID: 0} for hour in range(24)}
    words_by_hour[9] = {ALICE_ID: 2, BOB_ID: 1}

    return OverallStats(
        participants=[alice, bob],
        heatmap_matrix=[[0] * 24 for _ in range(7)],
        words_by_weekday=words_by_weekday,
        words_by_hour=words_by_hour,
    )


@pytest.fixture
def formatter() -> ChatFormatter:
    return ChatFormatter()


@pytest.fixture
def default_stats() -> OverallStats:
    return make_stats()


# ---------------------------------------------------------------------------
# Общая структура отчёта
# ---------------------------------------------------------------------------


def test_format_returns_non_empty_string(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = formatter.format(default_stats, ReportConfig())

    assert isinstance(report, str)
    assert report.strip()


def test_report_starts_with_dialogue_header(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    assert report.startswith("СТАТИСТИКА ДИАЛОГА: Алиса & Боб")


def test_requester_is_first_when_participants_order_is_reversed(
    formatter: ChatFormatter,
) -> None:
    stats = make_stats()
    alice, bob = stats.participants
    alice.is_requester = False
    bob.is_requester = True
    stats.participants = [bob, alice]

    report = visible(formatter.format(stats, ReportConfig()))

    assert report.startswith("СТАТИСТИКА ДИАЛОГА: Боб & Алиса")
    assert report.index("Боб (Вы):") < report.index("Алиса:")


def test_without_requester_original_order_is_kept(formatter: ChatFormatter) -> None:
    stats = make_stats()
    for participant in stats.participants:
        participant.is_requester = False

    report = visible(formatter.format(stats, ReportConfig()))

    assert report.startswith("СТАТИСТИКА ДИАЛОГА: Алиса & Боб")
    assert report.index("Алиса:") < report.index("Боб:")


def test_requester_block_is_marked_and_second_is_not(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    assert "Алиса (Вы):" in report
    assert "Боб:" in report
    assert "Боб (Вы):" not in report


def test_chat_top_words_are_preceded_by_separator(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    assert ("=" * 40) + "\nТОП СЛОВ ЧАТА:" in report


# ---------------------------------------------------------------------------
# Точные значения показателей
# ---------------------------------------------------------------------------


def test_participant_metrics_match_spec_sample(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    assert "- Сообщений: 1,420" in report
    assert "- Средняя длина сообщения: 42 симв." in report
    assert "- Среднее число слов: 7.2" in report
    assert "- Написано слов: 10,224" in report
    assert "- Матерных слов: 1.4% (топ: бля (2))" in report
    assert "- Открытий дня: 45" in report
    assert "- Открытий бесед: 32" in report
    assert "- Топ букв: п (100), р (50)" in report


def test_second_participant_metrics_are_rendered(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    assert "- Сообщений: 1,180" in report
    assert "- Написано слов: 8,496" in report


def test_media_line_sums_all_media_counters(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    # 50 фото + 20 видео + 10 голосовых + 5 прочих = 85.
    assert "- Стикеры: 120 | Медиа: 85 | Ссылки: 14" in report
    # 30 фото + 10 видео + 5 голосовых + 5 прочих = 50.
    assert "- Стикеры: 80 | Медиа: 50 | Ссылки: 7" in report


def test_zero_media_counters_are_rendered_as_zero(
    formatter: ChatFormatter,
) -> None:
    stats = make_stats(
        alice_media=(0, 0, 0, 0),
        alice_stickers=0,
        alice_links=0,
    )

    report = visible(formatter.format(stats, ReportConfig()))

    assert "- Стикеры: 0 | Медиа: 0 | Ссылки: 0" in report


# ---------------------------------------------------------------------------
# Топ слов, букв и мата; пустые значения
# ---------------------------------------------------------------------------


def test_chat_top_words_are_aggregated_across_participants(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    # привет: 60 + 30 = 90, дела: 50, мир: 40.
    assert "ТОП СЛОВ ЧАТА:" in report
    assert "1. привет — 90" in report
    assert "2. дела — 50" in report
    assert "3. мир — 40" in report
    assert (
        report.index("1. привет — 90")
        < report.index("2. дела — 50")
        < report.index("3. мир — 40")
    )


def test_empty_top_words_renders_none(formatter: ChatFormatter) -> None:
    stats = make_stats(alice_top_words=[], bob_top_words=[])

    report = visible(formatter.format(stats, ReportConfig()))

    assert "ТОП СЛОВ ЧАТА: нет" in report


def test_empty_top_letters_renders_none(formatter: ChatFormatter) -> None:
    stats = make_stats(alice_top_letters=[], bob_top_letters=[])

    report = visible(formatter.format(stats, ReportConfig()))

    assert report.count("- Топ букв: нет") == 2


def test_no_profanity_renders_zero_percent_and_none(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    assert "- Матерных слов: 0.0% (топ: нет)" in report


# ---------------------------------------------------------------------------
# Слова по дням недели и часам
# ---------------------------------------------------------------------------


def test_words_by_weekday_and_hour_are_rendered(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    assert "СЛОВА ПО ДНЯМ НЕДЕЛИ:" in report
    assert "Пн: Алиса — 3, Боб — 1" in report
    assert "СЛОВА ПО ЧАСАМ:" in report
    assert "09: Алиса — 2, Боб — 1" in report


def test_all_weekday_and_hour_rows_are_rendered(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    for label in WEEKDAY_LABELS:
        assert f"{label}: Алиса — " in report
    for hour in range(24):
        assert f"{hour:02d}: Алиса — " in report


# ---------------------------------------------------------------------------
# Учёт флагов ReportConfig
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "flag",
    [
        "total_messages",
        "avg_message_length_chars",
        "avg_words_per_message",
        "words_by_day_and_hour",
        "dialogue_openers",
        "top_words",
        "top_letters",
        "profanity_and_parasites",
        "media_and_stickers",
    ],
)
def test_disabled_flag_removes_its_block(
    formatter: ChatFormatter,
    default_stats: OverallStats,
    flag: str,
) -> None:
    markers = {
        "total_messages": "- Сообщений:",
        "avg_message_length_chars": "- Средняя длина сообщения:",
        "avg_words_per_message": "- Среднее число слов:",
        "words_by_day_and_hour": "СЛОВА ПО ДНЯМ НЕДЕЛИ:",
        "dialogue_openers": "- Открытий дня:",
        "top_words": "ТОП СЛОВ ЧАТА:",
        "top_letters": "- Топ букв:",
        "profanity_and_parasites": "- Матерных слов:",
        "media_and_stickers": "- Стикеры:",
    }
    config = ReportConfig(**{flag: False})

    report = visible(formatter.format(default_stats, config))

    assert markers[flag] not in report
    # Остальные блоки при этом остаются на месте.
    assert "СТАТИСТИКА ДИАЛОГА:" in report
    assert "Алиса (Вы):" in report


def test_disabled_words_by_day_and_hour_removes_both_sections(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(
        formatter.format(default_stats, ReportConfig(words_by_day_and_hour=False))
    )

    assert "СЛОВА ПО ДНЯМ НЕДЕЛИ:" not in report
    assert "СЛОВА ПО ЧАСАМ:" not in report


def test_disabled_dialogue_openers_removes_both_lines(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(
        formatter.format(default_stats, ReportConfig(dialogue_openers=False))
    )

    assert "- Открытий дня:" not in report
    assert "- Открытий бесед:" not in report


def test_all_flags_disabled_keeps_header_and_names(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    config = ReportConfig(
        total_messages=False,
        avg_message_length_chars=False,
        avg_words_per_message=False,
        words_by_day_and_hour=False,
        dialogue_openers=False,
        top_words=False,
        top_letters=False,
        profanity_and_parasites=False,
        media_and_stickers=False,
    )

    report = visible(formatter.format(default_stats, config))

    assert report.startswith("СТАТИСТИКА ДИАЛОГА: Алиса & Боб")
    assert "Алиса (Вы):" in report
    assert "Боб:" in report
    for marker in (
        "- Сообщений:",
        "- Средняя длина сообщения:",
        "- Среднее число слов:",
        "- Написано слов:",
        "СЛОВА ПО ДНЯМ НЕДЕЛИ:",
        "СЛОВА ПО ЧАСАМ:",
        "- Открытий дня:",
        "- Открытий бесед:",
        "ТОП СЛОВ ЧАТА:",
        "- Топ букв:",
        "- Матерных слов:",
        "- Стикеры:",
    ):
        assert marker not in report


def test_default_config_renders_all_sections(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = visible(formatter.format(default_stats, ReportConfig()))

    for marker in (
        "- Сообщений:",
        "- Средняя длина сообщения:",
        "- Среднее число слов:",
        "- Написано слов:",
        "СЛОВА ПО ДНЯМ НЕДЕЛИ:",
        "СЛОВА ПО ЧАСАМ:",
        "- Открытий дня:",
        "- Открытий бесед:",
        "ТОП СЛОВ ЧАТА:",
        "- Топ букв:",
        "- Матерных слов:",
        "- Стикеры:",
    ):
        assert marker in report


# ---------------------------------------------------------------------------
# Отсутствие эмодзи
# ---------------------------------------------------------------------------


def test_report_contains_no_emoji(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = formatter.format(default_stats, ReportConfig())

    assert_no_emoji(report)


def test_report_with_empty_data_contains_no_emoji(formatter: ChatFormatter) -> None:
    stats = make_stats(
        alice_top_words=[],
        bob_top_words=[],
        alice_top_letters=[],
        bob_top_letters=[],
        alice_top_profanity=[],
        alice_profanity_percentage=0.0,
    )

    report = formatter.format(stats, ReportConfig())

    assert_no_emoji(report)


def test_all_report_chunks_contain_no_emoji(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    chunks = formatter.format_chunks(default_stats, ReportConfig())

    assert chunks
    for chunk in chunks:
        assert_no_emoji(chunk)


# ---------------------------------------------------------------------------
# Сплиттер длинных сообщений
# ---------------------------------------------------------------------------


def test_split_short_text_returns_single_chunk(formatter: ChatFormatter) -> None:
    assert formatter.split("Короткий отчёт", limit=4000) == ["Короткий отчёт"]


def test_split_text_equal_to_limit_returns_single_chunk(
    formatter: ChatFormatter,
) -> None:
    text = "а" * 100

    assert formatter.split(text, limit=100) == [text]


def test_split_empty_text_returns_empty_list(formatter: ChatFormatter) -> None:
    assert formatter.split("", limit=4000) == []


def test_split_long_multiline_text_preserves_content_and_newlines(
    formatter: ChatFormatter,
) -> None:
    text = "".join(f"Строка номер {index:02d}\n" for index in range(50))

    chunks = formatter.split(text, limit=100)

    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert "".join(chunks) == text
    # Строки короче лимита, поэтому резать посреди строки не нужно.
    assert all(chunk.endswith("\n") for chunk in chunks[:-1])


def test_split_long_single_line_hard_splits(formatter: ChatFormatter) -> None:
    text = "б" * 1000

    chunks = formatter.split(text, limit=100)

    assert len(chunks) == 10
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert "".join(chunks) == text


@pytest.mark.parametrize("limit", [0, -1, -4000])
def test_split_rejects_non_positive_limit(
    formatter: ChatFormatter,
    limit: int,
) -> None:
    with pytest.raises(ValueError):
        formatter.split("текст", limit=limit)


def test_format_chunks_short_report_returns_single_chunk(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    chunks = formatter.format_chunks(default_stats, ReportConfig())

    assert isinstance(chunks, list)
    assert len(chunks) == 1
    assert chunks[0] == formatter.format(default_stats, ReportConfig())


def test_format_chunks_splits_report_longer_than_4000(
    formatter: ChatFormatter,
) -> None:
    long_name = "ОченьДлинноеИмяУчастника" * 15
    stats = make_stats(alice_name=long_name, bob_name=long_name)
    config = ReportConfig()

    full = formatter.format(stats, config)
    chunks = formatter.format_chunks(stats, config)

    assert len(full) > 4000
    assert len(chunks) > 1
    assert all(len(chunk) <= 4000 for chunk in chunks)
    assert "".join(chunks) == full


def test_format_chunks_respects_custom_limit(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    chunks = formatter.format_chunks(default_stats, ReportConfig(), limit=200)

    assert len(chunks) > 1
    assert all(len(chunk) <= 200 for chunk in chunks)
    assert "".join(chunks) == formatter.format(default_stats, ReportConfig())


@pytest.mark.parametrize("limit", [0, -1])
def test_format_chunks_rejects_non_positive_limit(
    formatter: ChatFormatter,
    default_stats: OverallStats,
    limit: int,
) -> None:
    with pytest.raises(ValueError):
        formatter.format_chunks(default_stats, ReportConfig(), limit=limit)


# ---------------------------------------------------------------------------
# Отсутствие побочных эффектов
# ---------------------------------------------------------------------------


def test_format_does_not_mutate_inputs(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    config = ReportConfig()
    stats_before = default_stats.model_dump()
    config_before = config.model_dump()

    formatter.format(default_stats, config)

    assert default_stats.model_dump() == stats_before
    assert config.model_dump() == config_before


def test_report_uses_html_markup(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = formatter.format(default_stats, ReportConfig())

    assert "<b>" in report and "</b>" in report
    assert "<code>" in report and "</code>" in report
    assert "<pre>" in report and "</pre>" in report


# ---------------------------------------------------------------------------
# Безопасность HTML и отсутствие эмодзи в пользовательских данных
# ---------------------------------------------------------------------------


def test_display_names_are_html_escaped(formatter: ChatFormatter) -> None:
    stats = make_stats(
        alice_name="A & B <C>",
        bob_name="D > E",
    )

    report = formatter.format(stats, ReportConfig())

    assert "A &amp; B &lt;C&gt;" in report
    assert "D &gt; E" in report
    assert "<C>" not in report
    assert "D > E" not in report


def test_top_words_are_html_escaped(formatter: ChatFormatter) -> None:
    stats = make_stats(
        alice_top_words=[("<b>слово", 2)],
        bob_top_words=[],
    )

    report = formatter.format(stats, ReportConfig())

    assert "&lt;b&gt;слово" in report
    assert "<b>слово" not in report


def test_display_names_are_cleared_of_emoji(formatter: ChatFormatter) -> None:
    stats = make_stats(
        alice_name="Алиса 😀",
        bob_name="Боб 🎉",
    )

    report = formatter.format(stats, ReportConfig())

    assert_no_emoji(report)
    assert "Алиса" in visible(report)
    assert "Боб" in visible(report)


def test_empty_display_name_falls_back_to_user_id(formatter: ChatFormatter) -> None:
    stats = make_stats(
        alice_name="😀",
        bob_name="",
    )

    report = visible(formatter.format(stats, ReportConfig()))

    assert ALICE_ID in report
    assert BOB_ID in report


def test_header_uses_html_entity_for_ampersand(
    formatter: ChatFormatter,
    default_stats: OverallStats,
) -> None:
    report = formatter.format(default_stats, ReportConfig())

    assert "Алиса &amp; Боб" in report
    assert "Алиса & Боб" not in report


def test_balance_html_chunks_reopens_tags_on_boundaries() -> None:
    balanced = balance_html_chunks(["<pre>a\n", "b\n", "c</pre>\n"])

    assert balanced == [
        "<pre>a\n</pre>",
        "<pre>b\n</pre>",
        "<pre>c</pre>\n",
    ]


def test_balance_html_chunks_handles_nested_tags() -> None:
    balanced = balance_html_chunks(["<pre><code>a\n", "b</code></pre>\n"])

    assert balanced == [
        "<pre><code>a\n</code></pre>",
        "<pre><code>b</code></pre>\n",
    ]


def test_long_report_chunks_are_html_balanced(formatter: ChatFormatter) -> None:
    long_name = "ОченьДлинноеИмяУчастника" * 15
    stats = make_stats(alice_name=long_name, bob_name=long_name)

    chunks = balance_html_chunks(
        formatter.format_chunks(stats, ReportConfig())
    )

    assert len(chunks) > 1
    for chunk in chunks:
        for tag in ("b", "code", "pre"):
            assert chunk.count(f"<{tag}>") == chunk.count(f"</{tag}>")
