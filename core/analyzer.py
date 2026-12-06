"""Аналитический движок бизнес-метрик диалога."""

from __future__ import annotations

from collections import Counter
from datetime import date, time, timedelta
from typing import Sequence

from core.models import OverallStats, ParsedMessage, ParticipantStats
from core.text_processing import TextProcessor

_DAY_START = time(5, 0)
_DAY_OPENING_PAUSE = timedelta(minutes=90)
_CONVERSATION_OPENING_PAUSE = timedelta(minutes=180)

_HOURS_IN_DAY = 24
_DAYS_IN_WEEK = 7
_TOP_LEXIS_LIMIT = 10


class ChatAnalyzer:
    """Считает метрики активности, времени и медиа по сообщениям диалога."""

    def __init__(self) -> None:
        self._text_processor = TextProcessor()

    def analyze(
        self,
        messages: Sequence[ParsedMessage],
        participants: Sequence[ParticipantStats],
    ) -> OverallStats:
        """Строит ``OverallStats`` по сообщениям и двум участникам диалога."""
        participant_list = list(participants)
        if len(participant_list) != 2:
            raise ValueError("ChatAnalyzer.analyze() требует ровно двух участников")
        if participant_list[0].user_id == participant_list[1].user_id:
            raise ValueError("Участники диалога должны иметь разные user_id")

        ordered = sorted(messages, key=lambda message: message.date)
        stats = {
            participant.user_id: self._empty_stats(participant)
            for participant in participant_list
        }

        heatmap = [[0] * _HOURS_IN_DAY for _ in range(_DAYS_IN_WEEK)]
        words_by_weekday = self._empty_word_map(_DAYS_IN_WEEK, stats)
        words_by_hour = self._empty_word_map(_HOURS_IN_DAY, stats)
        top_words = {user_id: Counter[str]() for user_id in stats}
        top_letters = {user_id: Counter[str]() for user_id in stats}
        top_profanity = {user_id: Counter[str]() for user_id in stats}

        self._collect_activity(
            ordered,
            stats,
            heatmap,
            words_by_weekday,
            words_by_hour,
            top_words,
            top_letters,
            top_profanity,
        )
        self._finalize_lexis(stats, top_words, top_letters, top_profanity)
        self._detect_openings(ordered, stats)
        self._fill_averages(stats)

        return OverallStats(
            participants=[
                stats[participant.user_id] for participant in participant_list
            ],
            heatmap_matrix=heatmap,
            words_by_weekday=words_by_weekday,
            words_by_hour=words_by_hour,
        )

    @staticmethod
    def _empty_stats(participant: ParticipantStats) -> ParticipantStats:
        """Создаёт чистую копию участника, не изменяя входные данные."""
        return ParticipantStats(
            user_id=participant.user_id,
            display_name=participant.display_name,
            is_requester=participant.is_requester,
        )

    @staticmethod
    def _empty_word_map(
        size: int,
        stats: dict[str, ParticipantStats],
    ) -> dict[int, dict[str, int]]:
        return {
            index: {user_id: 0 for user_id in stats}
            for index in range(size)
        }

    def _collect_activity(
        self,
        messages: Sequence[ParsedMessage],
        stats: dict[str, ParticipantStats],
        heatmap: list[list[int]],
        words_by_weekday: dict[int, dict[str, int]],
        words_by_hour: dict[int, dict[str, int]],
        top_words: dict[str, Counter[str]],
        top_letters: dict[str, Counter[str]],
        top_profanity: dict[str, Counter[str]],
    ) -> None:
        for message in messages:
            weekday = message.date.weekday()
            hour = message.date.hour
            heatmap[weekday][hour] += 1

            participant = stats.get(message.from_id)
            if participant is None:
                continue

            participant.total_messages += 1
            participant.total_characters += message.char_count
            if not message.is_forward:
                participant.links_count += message.links_count
            self._count_media(participant, message.media_type)

            word_count = self._count_words(message)
            participant.total_words += word_count
            words_by_weekday[weekday][participant.user_id] += word_count
            words_by_hour[hour][participant.user_id] += word_count

            self._collect_lexis(
                participant.user_id,
                message,
                top_words,
                top_letters,
                top_profanity,
            )

    def _collect_lexis(
        self,
        user_id: str,
        message: ParsedMessage,
        top_words: dict[str, Counter[str]],
        top_letters: dict[str, Counter[str]],
        top_profanity: dict[str, Counter[str]],
    ) -> None:
        processed = self._text_processor.process(message)
        top_words[user_id].update(processed.words)
        top_letters[user_id].update(processed.letters)
        top_profanity[user_id].update(processed.profanity)

    def _finalize_lexis(
        self,
        stats: dict[str, ParticipantStats],
        top_words: dict[str, Counter[str]],
        top_letters: dict[str, Counter[str]],
        top_profanity: dict[str, Counter[str]],
    ) -> None:
        for user_id, participant in stats.items():
            participant.top_words = self._ranked(top_words[user_id])
            participant.top_letters = self._ranked(top_letters[user_id])
            participant.top_profanity = self._ranked(top_profanity[user_id])
            participant.profanity_count = sum(top_profanity[user_id].values())
            participant.profanity_percentage = (
                self._text_processor.profanity_percentage(
                    participant.profanity_count,
                    participant.total_words,
                )
            )

    @staticmethod
    def _ranked(counter: Counter[str]) -> list[tuple[str, int]]:
        ordered = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
        return ordered[:_TOP_LEXIS_LIMIT]

    def _count_words(self, message: ParsedMessage) -> int:
        """Считает слова, исключая ссылки и текст пересланных сообщений."""
        if message.is_forward:
            return 0
        cleaned = self._text_processor.remove_links(message.text_content)
        return len(self._text_processor.tokenize(cleaned))

    @staticmethod
    def _count_media(participant: ParticipantStats, media_type: str | None) -> None:
        if media_type is None:
            return
        if media_type == "photo":
            participant.photos_count += 1
        elif media_type == "sticker":
            participant.stickers_count += 1
        elif media_type == "video_file":
            participant.videos_count += 1
        elif media_type == "voice_message":
            participant.voice_count += 1
        else:
            participant.other_media_count += 1

    @staticmethod
    def _detect_openings(
        messages: Sequence[ParsedMessage],
        stats: dict[str, ParticipantStats],
    ) -> None:
        previous: ParsedMessage | None = None
        seen_days: set[date] = set()

        for message in messages:
            pause = (
                None if previous is None else message.date - previous.date
            )

            if message.date.time() >= _DAY_START:
                day = message.date.date()
                if day not in seen_days:
                    seen_days.add(day)
                    if pause is not None and pause >= _DAY_OPENING_PAUSE:
                        ChatAnalyzer._increment_opening(stats, message, "day")

            if (
                pause is not None
                and pause >= _CONVERSATION_OPENING_PAUSE
                and not message.is_reply
            ):
                ChatAnalyzer._increment_opening(stats, message, "conversation")

            previous = message

    @staticmethod
    def _increment_opening(
        stats: dict[str, ParticipantStats],
        message: ParsedMessage,
        kind: str,
    ) -> None:
        participant = stats.get(message.from_id)
        if participant is None:
            return
        if kind == "day":
            participant.day_openings_count += 1
        else:
            participant.conversation_openings_count += 1

    @staticmethod
    def _fill_averages(stats: dict[str, ParticipantStats]) -> None:
        for participant in stats.values():
            if participant.total_messages == 0:
                continue
            participant.avg_chars_per_message = (
                participant.total_characters / participant.total_messages
            )
            participant.avg_words_per_message = (
                participant.total_words / participant.total_messages
            )
