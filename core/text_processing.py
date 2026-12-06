"""Лингвистический процессинг: ссылки, лемматизация, мат и слова-паразиты."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

import pymorphy3

from core.models import ParsedMessage

_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_WORD_PATTERN = re.compile(r"[^\W\d_]+", re.UNICODE)
_URL_TRAILING_CHARS = ".,;:!?)]}'\"»"

# Базовые стоп-слова: предлоги, союзы, местоимения, частицы и служебные слова.
_RUSSIAN_STOP_WORDS: frozenset[str] = frozenset(
    {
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
        "всё",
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
        "её",
        "мне",
        "было",
        "вот",
        "от",
        "меня",
        "еще",
        "ещё",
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
    }
)

_ENGLISH_STOP_WORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "him",
        "his",
        "i",
        "if",
        "in",
        "is",
        "it",
        "its",
        "may",
        "me",
        "might",
        "must",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "she",
        "should",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "these",
        "they",
        "this",
        "those",
        "to",
        "us",
        "was",
        "we",
        "were",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)

STOP_WORDS: frozenset[str] = _RUSSIAN_STOP_WORDS | _ENGLISH_STOP_WORDS

_PARASITES: frozenset[str] = frozenset({"короче", "типа", "блин"})

# Корни мата с защитой от ложных срабатываний: слова вроде «колебания»,
# «употреблять», «хлеб», «бляха», «хутор» не должны детектироваться.
_PROFANITY_PATTERNS = (
    re.compile(r"ху[йеёяюи]"),
    re.compile(r"пизд"),
    re.compile(r"(?<![а-яё])бля[дт]"),
    re.compile(r"(?<![а-яё])бля(?![а-яё])"),
    re.compile(
        r"(?:(?<![а-яё])|"
        r"(?:за|на|вы|у|по|от|про|до|раз|с|из|пере|под|над|об|при|вз|ис|без|рас|недо|не|о))"
        r"еб[аёуи]"
    ),
)


@dataclass
class ProcessedText:
    """Результат обработки одного сообщения."""

    links: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    letters: dict[str, int] = field(default_factory=dict)
    profanity: list[str] = field(default_factory=list)
    parasites: list[str] = field(default_factory=list)


class TextProcessor:
    """Очистка и лингвистический анализ текста сообщений."""

    _morph: pymorphy3.MorphAnalyzer | None = None

    @classmethod
    def _analyzer(cls) -> pymorphy3.MorphAnalyzer:
        if cls._morph is None:
            cls._morph = pymorphy3.MorphAnalyzer()
        return cls._morph

    def tokenize(self, text: str) -> list[str]:
        """Приводит текст к нижнему регистру и выделяет слова без цифр и знаков."""
        return _WORD_PATTERN.findall(text.lower())

    def extract_links(self, text: str) -> list[str]:
        """Извлекает URL, сохраняя порядок, дубликаты и исходный регистр."""
        return [
            match.group(0).rstrip(_URL_TRAILING_CHARS)
            for match in _URL_PATTERN.finditer(text)
        ]

    def remove_links(self, text: str) -> str:
        """Удаляет URL и схлопывает лишние пробелы."""
        without_links = _URL_PATTERN.sub(" ", text)
        return " ".join(without_links.split())

    def lemmatize(self, text: str) -> list[str]:
        """Лемматизирует слова и отбрасывает стоп-слова."""
        analyzer = self._analyzer()
        lemmas: list[str] = []
        for token in self.tokenize(text):
            if token in STOP_WORDS:
                continue
            lemma = analyzer.parse(token)[0].normal_form
            if lemma in STOP_WORDS:
                continue
            lemmas.append(lemma)
        return lemmas

    def count_letters(self, text: str) -> dict[str, int]:
        """Считает частоту букв алфавита без цифр и знаков."""
        letters = Counter(letter for word in self.tokenize(text) for letter in word)
        return dict(letters)

    def find_profanity(self, text: str) -> list[str]:
        """Возвращает найденные матерные слова в порядке появления."""
        return [
            token
            for token in self.tokenize(text)
            if any(pattern.search(token) for pattern in _PROFANITY_PATTERNS)
        ]

    def find_parasites(self, text: str) -> list[str]:
        """Возвращает слова-паразиты в порядке появления."""
        return [token for token in self.tokenize(text) if token in _PARASITES]

    def profanity_percentage(self, profanity_count: int, total_words: int) -> float:
        """Считает долю мата от общего числа слов в процентах."""
        if total_words <= 0:
            return 0.0
        return (profanity_count / total_words) * 100

    def process(self, message: ParsedMessage) -> ProcessedText:
        """Обрабатывает сообщение; пересланные сообщения игнорируются."""
        if message.is_forward:
            return ProcessedText()

        text = message.text_content
        cleaned = self.remove_links(text)

        return ProcessedText(
            links=self.extract_links(text),
            words=self.lemmatize(cleaned),
            letters=self.count_letters(cleaned),
            profanity=self.find_profanity(cleaned),
            parasites=self.find_parasites(cleaned),
        )
