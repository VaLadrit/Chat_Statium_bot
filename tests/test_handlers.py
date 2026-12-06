"""Тесты хэндлеров бота и интеграционного FSM-сценария (этап 8).

Контракт модулей (фиксируется тестами, реализации пока нет):

``bot/config.py``
    - ``MAX_FILE_SIZE = 20 * 1024 * 1024`` — максимальный размер файла в байтах;
    - ``Config`` — конфигурация с полями ``bot_token`` и ``max_file_size``
      (по умолчанию равен ``MAX_FILE_SIZE``);
    - ``load_config()`` читает токен из переменной окружения ``BOT_TOKEN``,
      а при её отсутствии/пустом значении выбрасывает ``RuntimeError``.

``bot/handlers/start.py``
    - ``router`` с именем ``"start"``;
    - ``async start_handler(message, state)`` отправляет инструкцию из SPEC
      (Telegram Desktop, «Экспорт истории чата», JSON, ``result.json``) и
      переводит FSM в ``ReportStates.waiting_for_file``.

``bot/handlers/upload.py``
    - ``router`` с именем ``"upload"``;
    - ``async upload_handler(message, state, bot)``:
        * принимает только файлы с расширением ``.json`` (без учёта регистра);
        * при размере > ``MAX_FILE_SIZE`` отвечает точным текстом
          «Файл превышает лимит 20 МБ. Пожалуйста, экспортируйте историю без
          медиафайлов.» и не скачивает файл;
        * скачивает файл через ``await bot.download(document)`` и читает байты;
        * парсит через ``TelegramParser(requester_id=..., requester_username=...)``;
        * при ``ParserError`` отвечает
          «Ошибка обработки файла: <причина>. Попробуйте сделать экспорт заново.»
          и остаётся в ``waiting_for_file``;
        * при успехе сохраняет в FSM данные ``parse_result`` (``ParseResult``) и
          ``config`` (``ReportConfig()``), переводит FSM в ``configuring`` и
          отправляет меню «Настройки отчёта» с ``main_menu_keyboard()``.

``bot/handlers/settings.py``
    - ``router`` с именем ``"settings"``;
    - ``async open_section_handler(callback, state)`` — редактирует сообщение на
      экран раздела с ``section_keyboard(...)``;
    - ``async toggle_metric_handler(callback, state)`` — инвертирует флаг в
      сохранённом ``ReportConfig``, сохраняет его и обновляет клавиатуру через
      ``callback.message.edit_reply_markup``;
    - ``async back_to_main_handler(callback, state)`` — возвращает главное меню;
    - ``async generate_report_handler(callback, state, bot)``:
        * без сохранённого ``parse_result`` показывает alert и ничего не генерирует;
        * заменяет текст сообщения на «Генерирую карточки и отчёт...»;
        * запускает ``ChatAnalyzer``, ``ChatVisualizer`` и ``ChatFormatter``;
        * отправляет медиагруппу из двух PNG (титул + heatmap) через
          ``bot.send_media_group``;
        * отправляет текстовый отчёт частями через ``bot.send_message``;
        * очищает FSM-состояние и данные.

``bot/main.py``
    - ``create_bot(token) -> Bot``;
    - ``create_dispatcher() -> Dispatcher`` с ``MemoryStorage`` и роутерами
      ``start``, ``upload``, ``settings``.

На этапе Red реализации хэндлеров, конфигурации и точки входа ещё нет,
поэтому модуль ожидаемо падает уже на импорте.
"""

from __future__ import annotations

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram import Bot, Dispatcher, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardMarkup,
    InputMediaPhoto,
)

from bot.config import MAX_FILE_SIZE, Config, load_config
from bot.handlers.settings import (
    back_to_main_handler,
    generate_report_handler,
    open_section_handler,
    router as settings_router,
    toggle_metric_handler,
)
from bot.handlers.start import router as start_router, start_handler
from bot.handlers.upload import router as upload_router, upload_handler
from bot.keyboards.inline import (
    CALLBACK_GENERATE,
    CALLBACK_MAIN_MENU,
    CALLBACK_SECTION_PREFIX,
    CALLBACK_TOGGLE_PREFIX,
    SECTION_FIELDS,
    SECTION_TITLES,
    main_menu_keyboard,
    section_keyboard,
)
from bot.main import create_bot, create_dispatcher
from bot.states.session import ReportStates
from core.models import ReportConfig
from core.parser import (
    InvalidTelegramJsonError,
    NotEnoughParticipantsError,
    ParseResult,
    TelegramParser,
)

USER_ID = 1001
USERNAME = "alice"
CHAT_ID = 555
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

ALL_FIELDS = tuple(
    field for fields in SECTION_FIELDS.values() for field in fields
)
FIELD_TO_SECTION = {
    field: section
    for section, fields in SECTION_FIELDS.items()
    for field in fields
}


# ---------------------------------------------------------------------------
# Вспомогательные фабрики и проверки моков
# ---------------------------------------------------------------------------


def make_user(user_id: int = USER_ID, username: str | None = USERNAME) -> SimpleNamespace:
    return SimpleNamespace(id=user_id, username=username)


def make_document(
    file_name: str | None = "result.json",
    file_size: int | None = 1024,
) -> SimpleNamespace:
    return SimpleNamespace(
        file_id="file-id",
        file_name=file_name,
        file_size=file_size,
        file_unique_id="unique-id",
    )


def make_message(
    *,
    user: SimpleNamespace | None = None,
    document: SimpleNamespace | None = None,
    chat_id: int = CHAT_ID,
) -> MagicMock:
    message = MagicMock()
    message.from_user = user or make_user()
    message.chat = SimpleNamespace(id=chat_id)
    message.document = document
    message.text = ""
    message.answer = AsyncMock()
    message.edit_text = AsyncMock()
    message.edit_reply_markup = AsyncMock()
    return message


def make_callback(
    data: str,
    *,
    message: MagicMock | None = None,
    user: SimpleNamespace | None = None,
) -> MagicMock:
    callback = MagicMock()
    callback.data = data
    callback.from_user = user or make_user()
    callback.message = message or make_message()
    callback.answer = AsyncMock()
    return callback


def make_bot() -> MagicMock:
    bot = MagicMock()
    bot.download = AsyncMock()
    bot.send_media_group = AsyncMock()
    bot.send_message = AsyncMock()
    return bot


def call_text(mock: AsyncMock) -> str:
    """Возвращает текст первого вызова мока (позиционно или keyword)."""
    mock.assert_awaited()
    args, kwargs = mock.call_args
    if args:
        return args[0]
    text = kwargs.get("text")
    assert text is not None, "Вызов не содержит текста"
    return text


def call_reply_markup(mock: AsyncMock) -> InlineKeyboardMarkup:
    mock.assert_awaited()
    _, kwargs = mock.call_args
    markup = kwargs.get("reply_markup")
    assert isinstance(markup, InlineKeyboardMarkup)
    return markup


def button_callbacks(markup: InlineKeyboardMarkup) -> list[str]:
    return [
        button.callback_data
        for row in markup.inline_keyboard
        for button in row
    ]


def button_text(markup: InlineKeyboardMarkup, callback_data: str) -> str:
    matches = [
        button.text
        for row in markup.inline_keyboard
        for button in row
        if button.callback_data == callback_data
    ]
    assert len(matches) == 1
    return matches[0]


def send_media_group_kwargs(bot: MagicMock) -> dict:
    bot.send_media_group.assert_awaited()
    args, kwargs = bot.send_media_group.call_args
    if "media" in kwargs:
        return kwargs
    return {"chat_id": args[0], "media": args[1]}


def sent_texts(bot: MagicMock) -> list[str]:
    texts: list[str] = []
    for call in bot.send_message.call_args_list:
        args, kwargs = call
        if args and len(args) > 1:
            texts.append(args[1])
        else:
            texts.append(kwargs["text"])
    return texts


async def seed_state(
    state: FSMContext,
    *,
    config: ReportConfig | None = None,
    parse_result: ParseResult | None = None,
    report_state: object = ReportStates.configuring,
) -> None:
    await state.set_state(report_state)
    data: dict[str, object] = {}
    if config is not None:
        data["config"] = config
    if parse_result is not None:
        data["parse_result"] = parse_result
    await state.set_data(data)


@pytest.fixture
def state() -> FSMContext:
    storage = MemoryStorage()
    key = StorageKey(bot_id=42, chat_id=CHAT_ID, user_id=USER_ID)
    return FSMContext(storage=storage, key=key)


# ---------------------------------------------------------------------------
# Конфигурация
# ---------------------------------------------------------------------------


def test_max_file_size_is_twenty_megabytes() -> None:
    assert MAX_FILE_SIZE == 20 * 1024 * 1024


def test_config_defaults_to_max_file_size() -> None:
    config = Config(bot_token="123:ABC")

    assert config.bot_token == "123:ABC"
    assert config.max_file_size == MAX_FILE_SIZE


def test_load_config_reads_bot_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:ABC")

    config = load_config()

    assert isinstance(config, Config)
    assert config.bot_token == "123:ABC"


def test_load_config_requires_bot_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_TOKEN", raising=False)

    with pytest.raises(RuntimeError, match="BOT_TOKEN"):
        load_config()


def test_load_config_rejects_blank_bot_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "   ")

    with pytest.raises(RuntimeError, match="BOT_TOKEN"):
        load_config()


# ---------------------------------------------------------------------------
# Точка входа и роутеры
# ---------------------------------------------------------------------------


def test_create_bot_returns_aiogram_bot() -> None:
    bot = create_bot("123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ")

    assert isinstance(bot, Bot)
    assert bot.token == "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def test_create_dispatcher_uses_memory_storage() -> None:
    dispatcher = create_dispatcher()

    assert isinstance(dispatcher, Dispatcher)
    assert isinstance(dispatcher.storage, MemoryStorage)


def test_create_dispatcher_registers_all_routers() -> None:
    dispatcher = create_dispatcher()

    assert {"start", "upload", "settings"} <= {
        router.name for router in dispatcher.sub_routers
    }


@pytest.mark.parametrize(
    ("router", "name"),
    [
        (start_router, "start"),
        (upload_router, "upload"),
        (settings_router, "settings"),
    ],
)
def test_handler_modules_expose_named_routers(router: Router, name: str) -> None:
    assert isinstance(router, Router)
    assert router.name == name


# ---------------------------------------------------------------------------
# /start
# ---------------------------------------------------------------------------


async def test_start_sends_instruction_and_waits_for_file(state: FSMContext) -> None:
    message = make_message()

    await start_handler(message, state)

    text = call_text(message.answer)
    for fragment in (
        "Telegram Desktop",
        "Экспорт истории чата",
        "Снимите галочки",
        "JSON",
        "result.json",
    ):
        assert fragment in text

    assert await state.get_state() == ReportStates.waiting_for_file.state


# ---------------------------------------------------------------------------
# Загрузка файла
# ---------------------------------------------------------------------------


async def test_upload_rejects_non_json_file(
    state: FSMContext,
    sample_result_json_bytes: bytes,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    document = make_document("result.txt", len(sample_result_json_bytes))
    message = make_message(document=document)
    bot = make_bot()

    await upload_handler(message, state, bot)

    text = call_text(message.answer)
    assert "JSON" in text
    bot.download.assert_not_awaited()
    assert await state.get_state() == ReportStates.waiting_for_file.state


async def test_upload_accepts_uppercase_json_extension(
    state: FSMContext,
    sample_result_json_bytes: bytes,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    document = make_document("RESULT.JSON", len(sample_result_json_bytes))
    message = make_message(document=document)
    bot = make_bot()
    bot.download.return_value = io.BytesIO(sample_result_json_bytes)

    await upload_handler(message, state, bot)

    assert await state.get_state() == ReportStates.configuring.state


async def test_upload_rejects_file_over_limit(state: FSMContext) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    document = make_document(file_size=MAX_FILE_SIZE + 1)
    message = make_message(document=document)
    bot = make_bot()

    await upload_handler(message, state, bot)

    assert call_text(message.answer) == (
        "Файл превышает лимит 20 МБ. "
        "Пожалуйста, экспортируйте историю без медиафайлов."
    )
    bot.download.assert_not_awaited()
    assert await state.get_state() == ReportStates.waiting_for_file.state


async def test_upload_accepts_file_exactly_at_limit(
    state: FSMContext,
    sample_result_json_bytes: bytes,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    document = make_document(file_size=MAX_FILE_SIZE)
    message = make_message(document=document)
    bot = make_bot()
    bot.download.return_value = io.BytesIO(sample_result_json_bytes)

    await upload_handler(message, state, bot)

    assert await state.get_state() == ReportStates.configuring.state


async def test_upload_rejects_oversized_content_when_size_is_missing(
    state: FSMContext,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    monkeypatch.setattr("bot.handlers.upload.MAX_FILE_SIZE", 4)
    document = make_document(file_size=None)
    message = make_message(document=document)
    bot = make_bot()
    bot.download.return_value = io.BytesIO(b"12345")

    await upload_handler(message, state, bot)

    assert call_text(message.answer) == (
        "Файл превышает лимит 20 МБ. "
        "Пожалуйста, экспортируйте историю без медиафайлов."
    )
    bot.download.assert_awaited_once_with(document)
    assert await state.get_state() == ReportStates.waiting_for_file.state


async def test_upload_handles_download_failure(
    state: FSMContext,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    document = make_document()
    message = make_message(document=document)
    bot = make_bot()
    bot.download.side_effect = RuntimeError("network is down")

    await upload_handler(message, state, bot)

    assert "Не удалось скачать файл" in call_text(message.answer)
    assert await state.get_state() == ReportStates.waiting_for_file.state
    assert await state.get_data() == {}


async def test_upload_passes_requester_and_raw_content_to_parser(
    state: FSMContext,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    document = make_document()
    message = make_message(document=document)
    bot = make_bot()
    bot.download.return_value = io.BytesIO(b'{"messages": []}')

    with patch("bot.handlers.upload.TelegramParser") as parser_cls:
        parser_cls.return_value.parse.return_value = ParseResult(
            messages=[],
            participants=[],
        )

        await upload_handler(message, state, bot)

        parser_cls.assert_called_once_with(
            requester_id=USER_ID,
            requester_username=USERNAME,
        )
        parser_cls.return_value.parse.assert_called_once_with(b'{"messages": []}')

    bot.download.assert_awaited_once_with(document)


async def test_upload_caches_parse_result_and_shows_settings(
    state: FSMContext,
    sample_result_json_bytes: bytes,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    document = make_document(file_size=len(sample_result_json_bytes))
    message = make_message(document=document)
    bot = make_bot()
    bot.download.return_value = io.BytesIO(sample_result_json_bytes)

    await upload_handler(message, state, bot)

    data = await state.get_data()
    assert isinstance(data["parse_result"], ParseResult)
    assert isinstance(data["config"], ReportConfig)
    assert data["config"] == ReportConfig()
    assert await state.get_state() == ReportStates.configuring.state

    message.answer.assert_awaited_once()
    assert "Настройки отчёта" in call_text(message.answer)
    assert set(button_callbacks(call_reply_markup(message.answer))) == set(
        button_callbacks(main_menu_keyboard())
    )


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (InvalidTelegramJsonError("не удалось разобрать JSON"), "не удалось разобрать JSON"),
        (
            NotEnoughParticipantsError(
                "В файле недостаточно сообщений для построения статистики."
            ),
            "В файле недостаточно сообщений для построения статистики",
        ),
        (
            NotEnoughParticipantsError(
                "Для построения статистики требуется диалог двух участников."
            ),
            "Для построения статистики требуется диалог двух участников",
        ),
    ],
)
async def test_upload_reports_parser_errors(
    state: FSMContext,
    error: Exception,
    reason: str,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    message = make_message(document=make_document())
    bot = make_bot()
    bot.download.return_value = io.BytesIO(b"{}")

    with patch("bot.handlers.upload.TelegramParser") as parser_cls:
        parser_cls.return_value.parse.side_effect = error

        await upload_handler(message, state, bot)

    assert call_text(message.answer) == (
        f"Ошибка обработки файла: {reason}. "
        "Попробуйте сделать экспорт заново."
    )
    assert await state.get_state() == ReportStates.waiting_for_file.state
    assert await state.get_data() == {}


# ---------------------------------------------------------------------------
# Меню настроек: разделы, тумблеры, возврат
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("section", list(SECTION_FIELDS))
async def test_open_section_edits_message_with_section_keyboard(
    state: FSMContext,
    section: str,
) -> None:
    await seed_state(state, config=ReportConfig())
    callback = make_callback(f"{CALLBACK_SECTION_PREFIX}{section}")

    await open_section_handler(callback, state)

    text = call_text(callback.message.edit_text)
    assert dict(SECTION_TITLES)[section] in text
    markup = call_reply_markup(callback.message.edit_text)
    assert set(button_callbacks(markup)) == set(
        button_callbacks(section_keyboard(section, ReportConfig()))
    )
    callback.answer.assert_awaited()
    assert await state.get_state() == ReportStates.configuring.state


async def test_back_to_main_shows_main_menu(state: FSMContext) -> None:
    await seed_state(state, config=ReportConfig())
    callback = make_callback(CALLBACK_MAIN_MENU)

    await back_to_main_handler(callback, state)

    assert "Настройки отчёта" in call_text(callback.message.edit_text)
    markup = call_reply_markup(callback.message.edit_text)
    assert set(button_callbacks(markup)) == set(
        button_callbacks(main_menu_keyboard())
    )
    callback.answer.assert_awaited()


@pytest.mark.parametrize("field", ALL_FIELDS)
async def test_toggle_inverts_flag_and_updates_keyboard(
    state: FSMContext,
    field: str,
) -> None:
    config = ReportConfig()
    await seed_state(state, config=config)
    section = FIELD_TO_SECTION[field]
    callback = make_callback(f"{CALLBACK_TOGGLE_PREFIX}{field}")

    await toggle_metric_handler(callback, state)

    data = await state.get_data()
    updated = data["config"]
    assert isinstance(updated, ReportConfig)
    assert getattr(updated, field) is False
    for other in ALL_FIELDS:
        if other != field:
            assert getattr(updated, other) is getattr(config, other)

    markup = call_reply_markup(callback.message.edit_reply_markup)
    assert button_text(markup, f"{CALLBACK_TOGGLE_PREFIX}{field}").startswith("[ ] ")
    assert set(button_callbacks(markup)) == set(
        button_callbacks(section_keyboard(section, updated))
    )
    callback.answer.assert_awaited()


async def test_repeated_toggle_restores_flag(state: FSMContext) -> None:
    field = "media_and_stickers"
    await seed_state(state, config=ReportConfig())
    callback = make_callback(f"{CALLBACK_TOGGLE_PREFIX}{field}")

    await toggle_metric_handler(callback, state)
    await toggle_metric_handler(callback, state)

    data = await state.get_data()
    assert data["config"].media_and_stickers is True
    markup = call_reply_markup(callback.message.edit_reply_markup)
    assert button_text(markup, f"{CALLBACK_TOGGLE_PREFIX}{field}").startswith("[x] ")


async def test_toggle_without_uploaded_data_shows_alert(
    state: FSMContext,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    callback = make_callback(
        f"{CALLBACK_TOGGLE_PREFIX}total_messages",
    )

    await toggle_metric_handler(callback, state)

    callback.answer.assert_awaited()
    _, kwargs = callback.answer.call_args
    text = kwargs.get("text") or callback.answer.call_args.args[0]
    assert "загрузите файл" in text.lower()
    assert kwargs.get("show_alert") is True
    callback.message.edit_reply_markup.assert_not_awaited()


async def test_toggle_unknown_field_shows_alert_and_keeps_config(
    state: FSMContext,
) -> None:
    config = ReportConfig()
    await seed_state(state, config=config)
    callback = make_callback(f"{CALLBACK_TOGGLE_PREFIX}unknown_metric")

    await toggle_metric_handler(callback, state)

    callback.answer.assert_awaited()
    _, kwargs = callback.answer.call_args
    text = kwargs.get("text") or callback.answer.call_args.args[0]
    assert "Неизвестная настройка" in text
    assert kwargs.get("show_alert") is True
    assert (await state.get_data())["config"] == config
    callback.message.edit_reply_markup.assert_not_awaited()


# ---------------------------------------------------------------------------
# Генерация отчёта
# ---------------------------------------------------------------------------


async def test_generate_without_uploaded_file_shows_alert(
    state: FSMContext,
) -> None:
    await seed_state(state, config=ReportConfig())
    callback = make_callback(CALLBACK_GENERATE)
    bot = make_bot()

    await generate_report_handler(callback, state, bot)

    callback.answer.assert_awaited()
    _, kwargs = callback.answer.call_args
    text = kwargs.get("text") or callback.answer.call_args.args[0]
    assert "загрузите файл" in text.lower()
    assert kwargs.get("show_alert") is True
    callback.message.edit_text.assert_not_awaited()
    bot.send_media_group.assert_not_awaited()
    bot.send_message.assert_not_awaited()


# ---------------------------------------------------------------------------
# Интеграционный сценарий: /start -> файл -> настройки -> отчёт
# ---------------------------------------------------------------------------


async def test_full_fsm_scenario_from_start_to_report(
    state: FSMContext,
    sample_result_json_bytes: bytes,
) -> None:
    # /start
    start_message = make_message()
    await start_handler(start_message, state)
    assert await state.get_state() == ReportStates.waiting_for_file.state

    # Загрузка валидного экспорта
    bot = make_bot()
    document = make_document(file_size=len(sample_result_json_bytes))
    upload_message = make_message(document=document)
    bot.download.return_value = io.BytesIO(sample_result_json_bytes)

    await upload_handler(upload_message, state, bot)
    assert await state.get_state() == ReportStates.configuring.state
    assert "Настройки отчёта" in call_text(upload_message.answer)

    # Переход в раздел и выключение одной метрики
    section_callback = make_callback(f"{CALLBACK_SECTION_PREFIX}lexis")
    await open_section_handler(section_callback, state)
    section_callback.message.edit_text.assert_awaited_once()

    toggle_callback = make_callback(f"{CALLBACK_TOGGLE_PREFIX}top_words")
    await toggle_metric_handler(toggle_callback, state)
    assert (await state.get_data())["config"].top_words is False

    # Возврат в главное меню
    back_callback = make_callback(CALLBACK_MAIN_MENU)
    await back_to_main_handler(back_callback, state)
    back_callback.message.edit_text.assert_awaited_once()

    # Генерация отчёта
    generate_callback = make_callback(CALLBACK_GENERATE)
    await generate_report_handler(generate_callback, state, bot)

    assert call_text(generate_callback.message.edit_text) == (
        "Генерирую карточки и отчёт..."
    )

    media_kwargs = send_media_group_kwargs(bot)
    media = media_kwargs["media"]
    assert media_kwargs["chat_id"] == CHAT_ID
    assert len(media) == 2
    for item in media:
        assert isinstance(item, InputMediaPhoto)
        assert isinstance(item.media, BufferedInputFile)
        assert item.media.data.startswith(PNG_SIGNATURE)

    report_text = "\n".join(sent_texts(bot))
    assert "СТАТИСТИКА ДИАЛОГА" in report_text
    assert "Алиса" in report_text
    assert "Боб" in report_text
    assert "ТОП СЛОВ ЧАТА" not in report_text
    assert all(len(chunk) <= 4096 for chunk in sent_texts(bot))
    assert all(
        call.kwargs.get("parse_mode") == "HTML"
        for call in bot.send_message.call_args_list
    )

    generate_callback.answer.assert_awaited()
    assert await state.get_state() is None
    assert await state.get_data() == {}


async def test_generate_with_default_config_includes_lexical_metrics(
    state: FSMContext,
    sample_result_json_bytes: bytes,
) -> None:
    parse_result = TelegramParser(
        requester_id=USER_ID,
        requester_username=USERNAME,
    ).parse(sample_result_json_bytes)
    await seed_state(
        state,
        config=ReportConfig(),
        parse_result=parse_result,
    )
    callback = make_callback(CALLBACK_GENERATE)
    bot = make_bot()

    await generate_report_handler(callback, state, bot)

    report_text = "\n".join(sent_texts(bot))
    assert "ТОП СЛОВ ЧАТА:" in report_text
    assert "ТОП СЛОВ ЧАТА: нет" not in report_text
    assert "- Топ букв: нет" not in report_text


async def test_generation_falls_back_when_status_message_cannot_be_edited(
    state: FSMContext,
    sample_result_json_bytes: bytes,
) -> None:
    parse_result = TelegramParser().parse(sample_result_json_bytes)
    await seed_state(
        state,
        config=ReportConfig(),
        parse_result=parse_result,
    )
    callback = make_callback(CALLBACK_GENERATE)
    callback.message.edit_text = AsyncMock(side_effect=RuntimeError("edit failed"))
    bot = make_bot()

    await generate_report_handler(callback, state, bot)

    assert call_text(callback.message.answer) == "Генерирую карточки и отчёт..."
    callback.answer.assert_awaited()
    bot.send_media_group.assert_awaited_once()
    bot.send_message.assert_awaited()
    assert await state.get_state() is None
    assert await state.get_data() == {}


# ---------------------------------------------------------------------------
# Подготовка к релизу: очистка состояния, поток загрузки, ошибки генерации
# ---------------------------------------------------------------------------


async def test_start_clears_stale_state_data(state: FSMContext) -> None:
    await state.set_data(
        {
            "parse_result": object(),
            "config": ReportConfig(total_messages=False),
        }
    )

    await start_handler(make_message(), state)

    assert await state.get_data() == {}
    assert await state.get_state() == ReportStates.waiting_for_file.state


async def test_upload_reads_downloaded_stream_from_start(
    state: FSMContext,
    sample_result_json_bytes: bytes,
) -> None:
    await state.set_state(ReportStates.waiting_for_file)
    document = make_document(file_size=len(sample_result_json_bytes))
    message = make_message(document=document)
    bot = make_bot()
    stream = io.BytesIO(sample_result_json_bytes)
    stream.seek(0, io.SEEK_END)
    bot.download.return_value = stream

    await upload_handler(message, state, bot)

    assert await state.get_state() == ReportStates.configuring.state


async def test_generation_failure_reports_error_and_clears_state(
    state: FSMContext,
    sample_result_json_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parse_result = TelegramParser().parse(sample_result_json_bytes)
    await seed_state(
        state,
        config=ReportConfig(),
        parse_result=parse_result,
    )
    callback = make_callback(CALLBACK_GENERATE)
    bot = make_bot()

    def fail_build(*args: object, **kwargs: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("bot.handlers.settings._build_report", fail_build)

    await generate_report_handler(callback, state, bot)

    assert "Не удалось сгенерировать отчёт" in call_text(callback.message.answer)
    assert await state.get_state() is None
    assert await state.get_data() == {}
    bot.send_media_group.assert_not_awaited()
    bot.send_message.assert_not_awaited()
