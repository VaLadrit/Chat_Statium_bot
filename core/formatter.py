"""Формирование текстового отчёта по статистике диалога."""

from __future__ import annotations

import html
import re

from core.models import OverallStats, ParticipantStats, ReportConfig

DEFAULT_MESSAGE_LIMIT = 4000
_WEEKDAY_LABELS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
_SEPARATOR = "=" * 40
_TAG_PATTERN = re.compile(r"</?([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>")

# Эмодзи и их модификаторы не должны попадать в отчёт даже из имён участников.
_EMOJI_PATTERN = re.compile(
    "["
    "\U0001f000-\U0001faff"
    "\u00a9\u00ae\u2122\u2139"
    "\u2194-\u2199\u21a9-\u21aa"
    "\u231a-\u231b\u2328\u23cf\u23e9-\u23f3\u23f8-\u23fa"
    "\u24c2\u25aa-\u25ab\u25b6\u25c0\u25fb-\u25fe"
    "\u2600-\u27bf"
    "\u2934-\u2935\u2b05-\u2b07\u2b1b-\u2b1c\u2b50\u2b55"
    "\u3030\u303d\u3297\u3299\ufe0f\u200d\u20e3"
    "]"
)


def _clean(text: str) -> str:
    """Убирает эмодзи, лишние пробелы и экранирует HTML-спецсимволы."""
    without_emoji = _EMOJI_PATTERN.sub("", text)
    normalized = " ".join(without_emoji.split())
    return html.escape(normalized, quote=False)


def _display_name(participant: ParticipantStats) -> str:
    """Возвращает безопасное для HTML имя участника с фоллбэком на user_id."""
    return _clean(participant.display_name) or _clean(participant.user_id)


def _bold(text: str) -> str:
    return f"<b>{text}</b>"


def _code(text: str) -> str:
    return f"<code>{text}</code>"


def _pre(lines: list[str]) -> str:
    return "<pre>" + "\n".join(lines) + "</pre>"


def _safe_cut(text: str, limit: int) -> int:
    """Ищет безопасную позицию разреза, не разрывая HTML-тег или сущность."""
    cut = limit
    last_open = text.rfind("<", 0, cut)
    last_close = text.rfind(">", 0, cut)
    if last_open > last_close:
        cut = last_open

    last_ampersand = text.rfind("&", 0, cut)
    last_semicolon = text.rfind(";", 0, cut)
    if last_ampersand > last_semicolon:
        cut = last_ampersand

    return max(cut, 1)


def balance_html_chunks(chunks: list[str]) -> list[str]:
    """Закрывает и заново открывает HTML-теги на границах частей сообщения."""
    open_tags: list[tuple[str, str]] = []
    balanced: list[str] = []

    for chunk in chunks:
        prefix = "".join(opening for _, opening in open_tags)
        tags = list(open_tags)

        for match in _TAG_PATTERN.finditer(chunk):
            tag = match.group(1).lower()
            raw_tag = match.group(0)
            if raw_tag.startswith("</"):
                for index in range(len(tags) - 1, -1, -1):
                    if tags[index][0] == tag:
                        del tags[index:]
                        break
            elif not raw_tag.endswith("/>"):
                tags.append((tag, raw_tag))

        suffix = "".join(f"</{tag}>" for tag, _ in reversed(tags))
        balanced.append(f"{prefix}{chunk}{suffix}")
        open_tags = tags

    return balanced


class ChatFormatter:
    """Превращает ``OverallStats`` в компактный текстовый отчёт."""

    def format(self, stats: OverallStats, config: ReportConfig) -> str:
        """Собирает полный текст отчёта с учётом флагов ``ReportConfig``."""
        participants = self._ordered_participants(stats)
        lines: list[str] = [
            _bold(
                "СТАТИСТИКА ДИАЛОГА: "
                f"{_display_name(participants[0])} &amp; "
                f"{_display_name(participants[1])}"
            ),
            _SEPARATOR,
            "",
        ]

        for participant in participants:
            lines.extend(self._participant_block(participant, config))
            lines.append("")

        if config.words_by_day_and_hour:
            lines.extend(self._words_by_weekday(stats, participants))
            lines.append("")
            lines.extend(self._words_by_hour(stats, participants))
            lines.append("")

        if config.top_words:
            lines.append(_SEPARATOR)
            lines.extend(self._top_words(stats))
            lines.append("")

        return "\n".join(lines).rstrip() + "\n"

    def format_chunks(
        self,
        stats: OverallStats,
        config: ReportConfig,
        limit: int = DEFAULT_MESSAGE_LIMIT,
    ) -> list[str]:
        """Возвращает отчёт, разбитый на части не длиннее ``limit``."""
        if limit <= 0:
            raise ValueError("limit должен быть положительным")
        return self.split(self.format(stats, config), limit=limit)

    def split(self, text: str, limit: int = DEFAULT_MESSAGE_LIMIT) -> list[str]:
        """Режет текст на части не длиннее ``limit``, по возможности по строкам."""
        if limit <= 0:
            raise ValueError("limit должен быть положительным")
        if not text:
            return []
        if len(text) <= limit:
            return [text]

        chunks: list[str] = []
        remaining = text
        while len(remaining) > limit:
            cut = remaining.rfind("\n", 0, limit)
            if cut == -1:
                cut = _safe_cut(remaining, limit)
            else:
                cut += 1
            chunks.append(remaining[:cut])
            remaining = remaining[cut:]

        if remaining:
            chunks.append(remaining)
        return chunks

    @staticmethod
    def _ordered_participants(stats: OverallStats) -> list[ParticipantStats]:
        """Ставит запросившего отчёт первым, сохраняя порядок в остальных случаях."""
        participants = list(stats.participants)
        requesters = [participant for participant in participants if participant.is_requester]
        if len(requesters) == 1:
            requester = requesters[0]
            return [requester] + [
                participant for participant in participants if participant is not requester
            ]
        return participants

    def _participant_block(
        self,
        participant: ParticipantStats,
        config: ReportConfig,
    ) -> list[str]:
        title = _display_name(participant)
        if participant.is_requester:
            title += " (Вы)"
        lines = [f"{title}:"]

        if config.total_messages:
            lines.append(f"- Сообщений: {participant.total_messages:,}")
        if config.avg_message_length_chars:
            lines.append(
                "- Средняя длина сообщения: "
                f"{participant.avg_chars_per_message:.0f} симв."
            )
        if config.avg_words_per_message:
            lines.append(
                f"- Среднее число слов: {participant.avg_words_per_message:.1f}"
            )
            lines.append(f"- Написано слов: {participant.total_words:,}")
        if config.profanity_and_parasites:
            lines.append(
                "- Матерных слов: "
                f"{participant.profanity_percentage:.1f}% "
                f"(топ: {self._format_ranked(participant.top_profanity)})"
            )
        if config.dialogue_openers:
            lines.append(f"- Открытий дня: {participant.day_openings_count:,}")
            lines.append(
                f"- Открытий бесед: {participant.conversation_openings_count:,}"
            )
        if config.top_letters:
            lines.append(f"- Топ букв: {self._format_ranked(participant.top_letters)}")
        if config.media_and_stickers:
            media_total = (
                participant.photos_count
                + participant.videos_count
                + participant.voice_count
                + participant.other_media_count
            )
            lines.append(
                f"- Стикеры: {participant.stickers_count:,} | "
                f"Медиа: {media_total:,} | "
                f"Ссылки: {participant.links_count:,}"
            )

        return [_bold(lines[0])] + [_code(line) for line in lines[1:]]

    @staticmethod
    def _format_ranked(values: list[tuple[str, int]]) -> str:
        if not values:
            return "нет"
        return ", ".join(f"{_clean(value)} ({count:,})" for value, count in values)

    def _words_by_weekday(
        self,
        stats: OverallStats,
        participants: list[ParticipantStats],
    ) -> list[str]:
        lines = ["СЛОВА ПО ДНЯМ НЕДЕЛИ:"]
        for weekday, label in enumerate(_WEEKDAY_LABELS):
            counts = stats.words_by_weekday.get(weekday, {})
            lines.append(
                f"{label}: "
                + ", ".join(
                    f"{_display_name(participant)} — "
                    f"{counts.get(participant.user_id, 0):,}"
                    for participant in participants
                )
            )
        return [_pre(lines)]

    def _words_by_hour(
        self,
        stats: OverallStats,
        participants: list[ParticipantStats],
    ) -> list[str]:
        lines = ["СЛОВА ПО ЧАСАМ:"]
        for hour in range(24):
            counts = stats.words_by_hour.get(hour, {})
            lines.append(
                f"{hour:02d}: "
                + ", ".join(
                    f"{_display_name(participant)} — "
                    f"{counts.get(participant.user_id, 0):,}"
                    for participant in participants
                )
            )
        return [_pre(lines)]

    @staticmethod
    def _top_words(stats: OverallStats) -> list[str]:
        totals: dict[str, int] = {}
        for participant in stats.participants:
            for word, count in participant.top_words:
                totals[word] = totals.get(word, 0) + count

        if not totals:
            return [_pre(["ТОП СЛОВ ЧАТА: нет"])]

        lines = ["ТОП СЛОВ ЧАТА:"]
        ranked = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
        for index, (word, count) in enumerate(ranked, start=1):
            lines.append(f"{index}. {_clean(word)} — {count:,}")
        return [_pre(lines)]
