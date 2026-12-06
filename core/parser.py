"""Парсинг и валидация экспорта Telegram Desktop (``result.json``)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from core.models import ParsedMessage, ParticipantStats

_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_NON_DIGITS_RE = re.compile(r"\D")


class ParserError(Exception):
    """Базовое исключение парсера с понятным пользователю сообщением."""


class InvalidTelegramJsonError(ParserError):
    """Файл не является корректным JSON-экспортом Telegram."""


class NotEnoughParticipantsError(ParserError):
    """В файле недостаточно данных для построения диалога."""


@dataclass
class ParseResult:
    """Результат парсинга: сообщения диалога и ровно два участника."""

    messages: list[ParsedMessage]
    participants: list[ParticipantStats]


def _normalize_id(value: Any) -> set[str]:
    """Возвращает варианты идентификатора для нестрогого сопоставления."""
    text = str(value).strip().lstrip("@").casefold()
    if not text:
        return set()
    variants = {text}
    digits = _NON_DIGITS_RE.sub("", text)
    if digits:
        variants.add(digits)
    return variants


def _parse_date(raw: dict[str, Any]) -> datetime:
    """Разбирает дату сообщения из ``date`` с фоллбэком на ``date_unixtime``."""
    value = raw.get("date")
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            parsed = None
        if parsed is not None:
            return parsed.replace(tzinfo=None)

    unixtime = raw.get("date_unixtime")
    if unixtime is not None:
        try:
            return datetime.fromtimestamp(float(unixtime), tz=timezone.utc).replace(
                tzinfo=None
            )
        except (TypeError, ValueError, OverflowError, OSError):
            pass

    raise InvalidTelegramJsonError(
        "Файл не является корректным JSON-экспортом Telegram: "
        "у сообщения отсутствует корректная дата."
    )


def _extract_text(raw: dict[str, Any]) -> str:
    """Склеивает текстовые сущности сообщения в единую строку."""
    entities = raw.get("text_entities")
    if isinstance(entities, list):
        parts = [
            entity["text"]
            for entity in entities
            if isinstance(entity, dict) and isinstance(entity.get("text"), str)
        ]
        if parts:
            return "".join(parts)

    text = raw.get("text")
    if isinstance(text, str):
        return text
    if isinstance(text, list):
        return "".join(
            part
            if isinstance(part, str)
            else part.get("text", "")
            if isinstance(part, dict)
            else ""
            for part in text
        )
    return ""


def _infer_media_type(raw: dict[str, Any]) -> str | None:
    media_type = raw.get("media_type")
    if isinstance(media_type, str) and media_type:
        return media_type
    for key in ("photo", "sticker", "video_file", "voice_message", "video_message"):
        if raw.get(key):
            return key
    return None


def _build_message(raw: dict[str, Any]) -> ParsedMessage:
    message_id = raw.get("id")
    if message_id is None:
        raise InvalidTelegramJsonError(
            "Файл не является корректным JSON-экспортом Telegram: "
            "у сообщения отсутствует идентификатор."
        )

    text_content = _extract_text(raw)
    try:
        return ParsedMessage(
            id=message_id,
            date=_parse_date(raw),
            from_id=str(raw.get("from_id") or raw.get("from") or ""),
            from_name=str(raw.get("from") or raw.get("from_id") or ""),
            text_content=text_content,
            is_forward=bool(
                raw.get("forwarded_from")
                or raw.get("forwarded_from_id")
                or raw.get("forwarded_from_name")
            ),
            is_reply=raw.get("reply_to_message_id") is not None,
            media_type=_infer_media_type(raw),
            links_count=len(_URL_RE.findall(text_content)),
            char_count=len(text_content),
        )
    except ValidationError as exc:
        raise InvalidTelegramJsonError(
            "Файл не является корректным JSON-экспортом Telegram: "
            "структура сообщения не соответствует экспорту."
        ) from exc


class TelegramParser:
    """Парсер ``result.json`` с выделением топ-2 участников диалога."""

    def __init__(
        self,
        requester_id: int | str | None = None,
        requester_username: str | None = None,
    ) -> None:
        self.requester_id = requester_id
        self.requester_username = requester_username

    def parse(self, raw: bytes | str | dict[str, Any]) -> ParseResult:
        data = self._load(raw)
        self._validate_export(data)
        messages = self._collect_messages(data["messages"])

        if len(messages) < 2:
            raise NotEnoughParticipantsError(
                "В файле недостаточно сообщений для построения статистики "
                "(требуется минимум 2 сообщения от участников)."
            )

        selected = self._select_participants(messages)
        if len(selected) < 2:
            raise NotEnoughParticipantsError(
                "Для построения статистики требуется диалог двух участников."
            )

        selected_ids = set(selected)
        dialogue = [message for message in messages if message.from_id in selected_ids]
        participants = self._build_participants(dialogue, selected)
        return ParseResult(messages=dialogue, participants=participants)

    @staticmethod
    def _load(raw: bytes | str | dict[str, Any]) -> dict[str, Any]:
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, bytes):
            try:
                raw = raw.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise InvalidTelegramJsonError(
                    "Файл не является корректным JSON-экспортом Telegram: "
                    "не удалось прочитать текст файла."
                ) from exc
        if not isinstance(raw, str):
            raise InvalidTelegramJsonError(
                "Файл не является корректным JSON-экспортом Telegram."
            )
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            raise InvalidTelegramJsonError(
                "Файл не является корректным JSON-экспортом Telegram: "
                "не удалось разобрать JSON."
            ) from exc

    @staticmethod
    def _validate_export(data: Any) -> None:
        if not isinstance(data, dict):
            raise InvalidTelegramJsonError(
                "Файл не является корректным JSON-экспортом Telegram: "
                "ожидался объект."
            )

        export_type = data.get("type")
        if not isinstance(export_type, str) or not export_type.strip():
            raise InvalidTelegramJsonError(
                "Файл не является корректным JSON-экспортом Telegram: "
                "не указан тип экспорта."
            )

        messages = data.get("messages")
        if not isinstance(messages, list):
            raise InvalidTelegramJsonError(
                "Файл не является корректным JSON-экспортом Telegram: "
                "отсутствует список сообщений."
            )

    @staticmethod
    def _collect_messages(raw_messages: list[Any]) -> list[ParsedMessage]:
        messages: list[ParsedMessage] = []
        for raw in raw_messages:
            if not isinstance(raw, dict):
                raise InvalidTelegramJsonError(
                    "Файл не является корректным JSON-экспортом Telegram: "
                    "элемент списка сообщений имеет неверный формат."
                )
            if raw.get("type") != "message":
                continue
            message = _build_message(raw)
            if not message.from_id:
                continue
            messages.append(message)
        return messages

    @staticmethod
    def _select_participants(messages: list[ParsedMessage]) -> list[str]:
        counts: dict[str, int] = {}
        for message in messages:
            counts[message.from_id] = counts.get(message.from_id, 0) + 1
        ordered = sorted(counts, key=lambda user_id: counts[user_id], reverse=True)
        return ordered[:2]

    def _build_participants(
        self,
        dialogue: list[ParsedMessage],
        selected: list[str],
    ) -> list[ParticipantStats]:
        stats: dict[str, ParticipantStats] = {}
        for user_id in selected:
            first = next(message for message in dialogue if message.from_id == user_id)
            stats[user_id] = ParticipantStats(
                user_id=user_id,
                display_name=first.from_name or user_id,
            )

        for message in dialogue:
            participant = stats[message.from_id]
            participant.total_messages += 1
            participant.total_characters += message.char_count

        requester = self._find_requester(list(stats.values()))
        if requester is not None:
            requester.is_requester = True
            ordered = [requester] + [
                participant
                for participant in stats.values()
                if participant is not requester
            ]
        else:
            ordered = sorted(
                stats.values(),
                key=lambda participant: (
                    -participant.total_characters,
                    -participant.total_messages,
                ),
            )
        return ordered

    def _find_requester(
        self,
        participants: list[ParticipantStats],
    ) -> ParticipantStats | None:
        for participant in participants:
            if self._matches_requester_id(participant):
                return participant
            if self._matches_requester_username(participant):
                return participant
        return None

    def _matches_requester_id(self, participant: ParticipantStats) -> bool:
        if self.requester_id is None:
            return False
        return bool(
            _normalize_id(self.requester_id) & _normalize_id(participant.user_id)
        )

    def _matches_requester_username(self, participant: ParticipantStats) -> bool:
        if not self.requester_username:
            return False
        username = self.requester_username.strip().lstrip("@").casefold()
        return username in {
            participant.display_name.casefold(),
            participant.user_id.casefold(),
        }
