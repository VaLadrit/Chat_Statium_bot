"""Формирование текстового отчёта по статистике диалога."""

from __future__ import annotations

from core.models import OverallStats, ParticipantStats, ReportConfig

DEFAULT_MESSAGE_LIMIT = 4000
_WEEKDAY_LABELS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
_SEPARATOR = "=" * 40


class ChatFormatter:
    """Превращает ``OverallStats`` в компактный текстовый отчёт."""

    def format(self, stats: OverallStats, config: ReportConfig) -> str:
        """Собирает полный текст отчёта с учётом флагов ``ReportConfig``."""
        participants = self._ordered_participants(stats)
        lines: list[str] = [
            "СТАТИСТИКА ДИАЛОГА: "
            f"{participants[0].display_name} & {participants[1].display_name}",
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
                cut = limit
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
        title = participant.display_name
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

        return lines

    @staticmethod
    def _format_ranked(values: list[tuple[str, int]]) -> str:
        if not values:
            return "нет"
        return ", ".join(f"{value} ({count:,})" for value, count in values)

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
                    f"{participant.display_name} — {counts.get(participant.user_id, 0):,}"
                    for participant in participants
                )
            )
        return lines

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
                    f"{participant.display_name} — {counts.get(participant.user_id, 0):,}"
                    for participant in participants
                )
            )
        return lines

    @staticmethod
    def _top_words(stats: OverallStats) -> list[str]:
        totals: dict[str, int] = {}
        for participant in stats.participants:
            for word, count in participant.top_words:
                totals[word] = totals.get(word, 0) + count

        if not totals:
            return ["ТОП СЛОВ ЧАТА: нет"]

        lines = ["ТОП СЛОВ ЧАТА:"]
        ranked = sorted(totals.items(), key=lambda item: (-item[1], item[0]))
        for index, (word, count) in enumerate(ranked, start=1):
            lines.append(f"{index}. {word} — {count:,}")
        return lines
