"""Тесты лингвистического процессинга и очистки текста (этап 3).

Контракт модуля ``core.text_processing`` (фиксируется тестами, реализации
пока нет):

- ``TextProcessor()`` — основной класс обработки текста;
- ``ProcessedText`` — результат обработки одного сообщения с полями
  ``links`` (найденные URL), ``words`` (леммы без стоп-слов), ``letters``
  (частоты букв), ``profanity`` (найденный мат) и ``parasites``
  (слова-паразиты);
- ``TextProcessor.process(message)`` принимает ``ParsedMessage``;
  сообщения с ``is_forward == True`` полностью игнорируются;
- ссылки вырезаются из текста и не участвуют в подсчёте слов, букв, мата
  и слов-паразитов;
- ``TextProcessor.profanity_percentage(profanity_count, total_words)``
  считает процент мата и возвращает ``0.0`` при нулевом числе слов.

На этапе Red реализации ``core.text_processing`` ещё нет, поэтому модуль
ожидаемо падает уже на импорте.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from core.models import ParsedMessage
from core.text_processing import ProcessedText, TextProcessor


def parsed_message(text: str, *, is_forward: bool = False) -> ParsedMessage:
    """Собирает валидированное сообщение для тестов обработки текста."""
    return ParsedMessage(
        id=1,
        date=datetime(2024, 3, 4, 12, 0),
        from_id="user1001",
        from_name="Алиса",
        text_content=text,
        is_forward=is_forward,
        is_reply=False,
        links_count=0,
        char_count=len(text),
    )


@pytest.fixture
def processor() -> TextProcessor:
    return TextProcessor()


# ---------------------------------------------------------------------------
# Токенизация
# ---------------------------------------------------------------------------


def test_tokenize_lowercases_and_strips_punctuation(processor: TextProcessor) -> None:
    assert processor.tokenize("Привет, МИР! Как дела?") == [
        "привет",
        "мир",
        "как",
        "дела",
    ]


def test_tokenize_drops_numbers_and_special_characters(
    processor: TextProcessor,
) -> None:
    assert processor.tokenize("слово123 456 !!! @@@ ещё") == ["слово", "ещё"]


def test_tokenize_keeps_hyphenated_parts_as_separate_words(
    processor: TextProcessor,
) -> None:
    assert processor.tokenize("как-то раз") == ["как", "то", "раз"]


@pytest.mark.parametrize("text", ["", "   ", "!!! ??? ...", "123 456"])
def test_tokenize_empty_or_noise_only_returns_empty(
    processor: TextProcessor,
    text: str,
) -> None:
    assert processor.tokenize(text) == []


# ---------------------------------------------------------------------------
# Ссылки: извлечение и удаление из текста
# ---------------------------------------------------------------------------


def test_extract_links_finds_http_and_https(processor: TextProcessor) -> None:
    text = "Первая https://example.com/a?b=1 и вторая http://test.ru"

    assert processor.extract_links(text) == [
        "https://example.com/a?b=1",
        "http://test.ru",
    ]


def test_extract_links_ignores_trailing_punctuation(
    processor: TextProcessor,
) -> None:
    text = "Ссылка (https://example.com/path), и ещё https://test.ru."

    assert processor.extract_links(text) == [
        "https://example.com/path",
        "https://test.ru",
    ]


def test_extract_links_is_case_insensitive_for_scheme(
    processor: TextProcessor,
) -> None:
    assert processor.extract_links("Смотри HTTP://EXAMPLE.COM") == [
        "HTTP://EXAMPLE.COM"
    ]


def test_extract_links_preserves_duplicates(processor: TextProcessor) -> None:
    text = "https://example.com https://example.com"

    assert processor.extract_links(text) == [
        "https://example.com",
        "https://example.com",
    ]


@pytest.mark.parametrize("text", ["", "просто текст", "example.com без схемы"])
def test_extract_links_without_urls_returns_empty(
    processor: TextProcessor,
    text: str,
) -> None:
    assert processor.extract_links(text) == []


def test_remove_links_removes_urls_and_collapses_spaces(
    processor: TextProcessor,
) -> None:
    text = "Смотри   https://example.com/a?b=1   и всё"

    assert processor.remove_links(text) == "Смотри и всё"


def test_remove_links_on_link_only_text_returns_empty(
    processor: TextProcessor,
) -> None:
    assert processor.remove_links("https://example.com") == ""


def test_remove_links_keeps_plain_text_untouched(
    processor: TextProcessor,
) -> None:
    assert processor.remove_links("  обычный текст  ") == "обычный текст"


# ---------------------------------------------------------------------------
# Лемматизация и стоп-слова
# ---------------------------------------------------------------------------


def test_lemmatize_returns_normal_forms(processor: TextProcessor) -> None:
    assert processor.lemmatize("машины коты бежали читал красивые") == [
        "машина",
        "кот",
        "бежать",
        "читать",
        "красивый",
    ]


@pytest.mark.parametrize(
    "stop_word",
    [
        "и",
        "в",
        "не",
        "на",
        "что",
        "я",
        "ты",
        "с",
        "как",
        "а",
        "то",
        "все",
        "она",
        "так",
        "его",
        "но",
        "да",
        "к",
        "у",
        "же",
        "вы",
        "за",
        "бы",
        "по",
        "только",
        "ее",
        "мне",
        "было",
        "вот",
        "от",
        "меня",
        "еще",
        "нет",
        "о",
        "из",
        "ему",
        "теперь",
        "когда",
        "даже",
        "ну",
        "вдруг",
        "ли",
        "если",
        "уже",
        "или",
        "ни",
        "быть",
        "был",
        "него",
        "до",
        "вас",
        "нибудь",
        "опять",
    ],
)
def test_lemmatize_filters_stop_words(
    processor: TextProcessor,
    stop_word: str,
) -> None:
    assert processor.lemmatize(stop_word) == []


def test_lemmatize_filters_stop_words_inside_sentence(
    processor: TextProcessor,
) -> None:
    assert processor.lemmatize("Она сказала что это было очень смешно") == [
        "сказать",
        "это",
        "очень",
        "смешно",
    ]


def test_lemmatize_keeps_latin_words(processor: TextProcessor) -> None:
    assert processor.lemmatize("Hello МИР world") == ["hello", "мир", "world"]


@pytest.mark.parametrize("text", ["", "   ", "!!! ???"])
def test_lemmatize_empty_or_noise_only_returns_empty(
    processor: TextProcessor,
    text: str,
) -> None:
    assert processor.lemmatize(text) == []


# ---------------------------------------------------------------------------
# Частотный анализ букв
# ---------------------------------------------------------------------------


def test_count_letters_counts_only_alphabet_letters(
    processor: TextProcessor,
) -> None:
    letters = processor.count_letters("Привет, мир! 123 --")

    assert letters == {"п": 1, "р": 2, "и": 2, "в": 1, "е": 1, "т": 1, "м": 1}


def test_count_letters_is_case_insensitive(processor: TextProcessor) -> None:
    assert processor.count_letters("Аа Бб") == {"а": 2, "б": 2}


def test_count_letters_includes_yo(processor: TextProcessor) -> None:
    assert processor.count_letters("ёж Ёлка") == {"ё": 2, "ж": 1, "л": 1, "к": 1, "а": 1}


@pytest.mark.parametrize("text", ["", "   ", "12345 !!!", "https://example.com"])
def test_count_letters_empty_or_no_letters_returns_empty(
    processor: TextProcessor,
    text: str,
) -> None:
    # URL без текста не содержит «словесных» букв для отчёта: ссылки
    # обрабатываются отдельно, поэтому здесь ожидается пустой результат.
    if text.startswith("http"):
        assert processor.count_letters(processor.remove_links(text)) == {}
    else:
        assert processor.count_letters(text) == {}


# ---------------------------------------------------------------------------
# Детекция обсценной лексики
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "word",
    [
        "хуй",
        "хуя",
        "хуем",
        "нахуй",
        "охуел",
        "пизда",
        "пизды",
        "пиздец",
        "блядь",
        "блять",
        "бляди",
        "бля",
        "хуи",
        "ебать",
        "ебал",
        "заебал",
        "ебанутый",
    ],
)
def test_find_profanity_detects_profane_words(
    processor: TextProcessor,
    word: str,
) -> None:
    assert processor.find_profanity(word) == [word]


@pytest.mark.parametrize(
    "word",
    [
        "колебания",
        "скипидар",
        "страховка",
        "страховать",
        "употреблять",
        "рублей",
        "сукно",
        "хутор",
        "бляха",
        "бляшка",
        "учебник",
        "требовать",
        "хлеб",
    ],
)
def test_find_profanity_has_no_false_positives(
    processor: TextProcessor,
    word: str,
) -> None:
    assert processor.find_profanity(word) == []


def test_find_profanity_is_case_insensitive(processor: TextProcessor) -> None:
    assert processor.find_profanity("ХУЙ и Пиздец") == ["хуй", "пиздец"]


def test_find_profanity_handles_punctuation(processor: TextProcessor) -> None:
    assert processor.find_profanity("Да, хуй! (пизда)") == ["хуй", "пизда"]


def test_find_profanity_ignores_links(processor: TextProcessor) -> None:
    text = "Смотри https://хуй.example.com и всё"

    assert processor.find_profanity(processor.remove_links(text)) == []


@pytest.mark.parametrize("text", ["", "   ", "обычный текст"])
def test_find_profanity_without_profanity_returns_empty(
    processor: TextProcessor,
    text: str,
) -> None:
    assert processor.find_profanity(text) == []


# ---------------------------------------------------------------------------
# Слова-паразиты
# ---------------------------------------------------------------------------


def test_find_parasites_detects_common_parasites_in_order(
    processor: TextProcessor,
) -> None:
    text = "Короче, типа, блин, я устал"

    assert processor.find_parasites(text) == ["короче", "типа", "блин"]


@pytest.mark.parametrize(
    "word",
    ["короткий", "типичный", "блинчики", "корочка"],
)
def test_find_parasites_has_no_false_positives(
    processor: TextProcessor,
    word: str,
) -> None:
    assert processor.find_parasites(word) == []


@pytest.mark.parametrize("text", ["", "   ", "обычный текст"])
def test_find_parasites_without_parasites_returns_empty(
    processor: TextProcessor,
    text: str,
) -> None:
    assert processor.find_parasites(text) == []


# ---------------------------------------------------------------------------
# Процент мата
# ---------------------------------------------------------------------------


def test_profanity_percentage_basic(processor: TextProcessor) -> None:
    assert processor.profanity_percentage(2, 10) == 20.0


def test_profanity_percentage_rounds_to_float(
    processor: TextProcessor,
) -> None:
    assert processor.profanity_percentage(1, 3) == pytest.approx(33.333333, rel=1e-5)


def test_profanity_percentage_zero_words_returns_zero(
    processor: TextProcessor,
) -> None:
    assert processor.profanity_percentage(0, 0) == 0.0


def test_profanity_percentage_zero_profanity_returns_zero(
    processor: TextProcessor,
) -> None:
    assert processor.profanity_percentage(0, 100) == 0.0


def test_profanity_percentage_full_text_is_hundred(
    processor: TextProcessor,
) -> None:
    assert processor.profanity_percentage(5, 5) == 100.0


# ---------------------------------------------------------------------------
# Обработка сообщения целиком
# ---------------------------------------------------------------------------


def test_process_returns_processed_text(processor: TextProcessor) -> None:
    result = processor.process(parsed_message("Привет"))

    assert isinstance(result, ProcessedText)


def test_process_collects_all_metrics(processor: TextProcessor) -> None:
    message = parsed_message("Привет! https://zzz.example.com машины едут")

    result = processor.process(message)

    assert result.links == ["https://zzz.example.com"]
    assert result.words == ["привет", "машина", "ехать"]
    assert result.profanity == []
    assert result.parasites == []
    # Буквы из URL не должны попадать в частотный анализ.
    assert "z" not in result.letters
    assert "x" not in result.letters
    assert "l" not in result.letters
    assert "c" not in result.letters
    assert result.letters["п"] == 1


def test_process_detects_profanity_and_parasites(
    processor: TextProcessor,
) -> None:
    message = parsed_message("Короче, хуй, типа")

    result = processor.process(message)

    assert result.profanity == ["хуй"]
    assert result.parasites == ["короче", "типа"]


@pytest.mark.parametrize("text", ["", "   ", "!!! ???"])
def test_process_empty_message_returns_empty_result(
    processor: TextProcessor,
    text: str,
) -> None:
    result = processor.process(parsed_message(text))

    assert result.links == []
    assert result.words == []
    assert result.letters == {}
    assert result.profanity == []
    assert result.parasites == []


def test_process_ignores_forwarded_message(processor: TextProcessor) -> None:
    message = parsed_message(
        "Привет https://zzz.example.com хуй короче",
        is_forward=True,
    )

    result = processor.process(message)

    assert result.links == []
    assert result.words == []
    assert result.letters == {}
    assert result.profanity == []
    assert result.parasites == []


def test_process_does_not_ignore_non_forwarded_message(
    processor: TextProcessor,
) -> None:
    message = parsed_message("Привет хуй", is_forward=False)

    result = processor.process(message)

    assert result.words
    assert result.profanity == ["хуй"]


@pytest.mark.parametrize(
    "stop_word",
    ["the", "and", "is", "to", "of", "a", "in", "you"],
)
def test_lemmatize_filters_english_stop_words(
    processor: TextProcessor,
    stop_word: str,
) -> None:
    assert processor.lemmatize(stop_word) == []
