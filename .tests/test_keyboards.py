"""Тесты FSM-состояний и фабрик Inline-клавиатур (этап 7).

Контракт модулей (фиксируется тестами, реализации пока нет):

``bot.states.session``
    - ``ReportStates`` — наследник ``aiogram.fsm.state.StatesGroup``;
    - ровно три состояния с именами ``waiting_for_file``, ``configuring`` и
      ``generating`` (полные имена вида ``ReportStates:waiting_for_file``).

``bot.keyboards.inline``
    - ``CALLBACK_MAIN_MENU = "settings:main"`` — возврат на главный экран;
    - ``CALLBACK_GENERATE = "settings:generate"`` — запуск генерации отчёта;
    - ``CALLBACK_SECTION_PREFIX = "settings:section:"`` — переход в раздел,
      полный callback: ``settings:section:<section>``;
    - ``CALLBACK_TOGGLE_PREFIX = "settings:toggle:"`` — переключение метрики,
      полный callback: ``settings:toggle:<имя_поля_ReportConfig>``;
    - ``main_menu_keyboard() -> InlineKeyboardMarkup`` — четыре кнопки разделов
      («Базовая активность», «Время и диалоги», «Лексика и текст»,
      «Медиа и интерактив») и последняя кнопка «Сгенерировать отчёт»;
    - ``section_keyboard(section, config) -> InlineKeyboardMarkup`` — по одной
      кнопке-тумблеру на каждую метрику раздела и последняя кнопка «Назад»
      с callback ``CALLBACK_MAIN_MENU``;
    - идентификаторы разделов: ``activity``, ``time``, ``lexis``, ``media``;
    - текст тумблера строго начинается с ``[x] `` (включено) или ``[ ] ``
      (выключено), после индикатора идёт непустое название метрики;
    - порядок метрик в разделе соответствует порядку полей ``ReportConfig``;
    - неизвестный раздел вызывает ``ValueError``;
    - фабрики не мутируют переданный ``ReportConfig``.

На этапе Red реализации ``bot.states.session`` и ``bot.keyboards.inline`` ещё
нет, поэтому модуль ожидаемо падает уже на импорте.
"""

from __future__ import annotations

import re

import pytest
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.keyboards.inline import (
    CALLBACK_GENERATE,
    CALLBACK_MAIN_MENU,
    CALLBACK_SECTION_PREFIX,
    CALLBACK_TOGGLE_PREFIX,
    main_menu_keyboard,
    section_keyboard,
)
from bot.states.session import ReportStates
from core.models import ReportConfig

# Ожидаемое распределение метрик ReportConfig по разделам меню.
EXPECTED_SECTIONS: dict[str, tuple[str, ...]] = {
    "activity": (
        "total_messages",
        "avg_message_length_chars",
        "avg_words_per_message",
    ),
    "time": (
        "words_by_day_and_hour",
        "dialogue_openers",
    ),
    "lexis": (
        "top_words",
        "top_letters",
        "profanity_and_parasites",
    ),
    "media": ("media_and_stickers",),
}

EXPECTED_SECTION_TITLES: dict[str, str] = {
    "activity": "Базовая активность",
    "time": "Время и диалоги",
    "lexis": "Лексика и текст",
    "media": "Медиа и интерактив",
}

FIELD_TO_SECTION: dict[str, str] = {
    field: section
    for section, fields in EXPECTED_SECTIONS.items()
    for field in fields
}

# В callback_data Telegram помещается не более 64 байт.
TELEGRAM_CALLBACK_LIMIT = 64

CHECKED_PREFIX = "[x] "
UNCHECKED_PREFIX = "[ ] "

_TOGGLE_TEXT_PATTERN = re.compile(r"^\[[ x]\] \S")


def flat_buttons(markup: InlineKeyboardMarkup) -> list[InlineKeyboardButton]:
    return [button for row in markup.inline_keyboard for button in row]


def button_by_callback(
    markup: InlineKeyboardMarkup,
    callback_data: str,
) -> InlineKeyboardButton:
    matches = [
        button
        for button in flat_buttons(markup)
        if button.callback_data == callback_data
    ]
    assert len(matches) == 1, (
        f"Ожидалась ровно одна кнопка с callback_data={callback_data!r}, "
        f"найдено {len(matches)}"
    )
    return matches[0]


def toggle_buttons(markup: InlineKeyboardMarkup) -> list[InlineKeyboardButton]:
    return [
        button
        for button in flat_buttons(markup)
        if button.callback_data.startswith(CALLBACK_TOGGLE_PREFIX)
    ]


# ---------------------------------------------------------------------------
# FSM-состояния
# ---------------------------------------------------------------------------


def test_report_states_is_states_group() -> None:
    assert issubclass(ReportStates, StatesGroup)


def test_report_states_expose_required_states() -> None:
    assert isinstance(ReportStates.waiting_for_file, State)
    assert isinstance(ReportStates.configuring, State)
    assert isinstance(ReportStates.generating, State)


def test_report_states_have_expected_full_names() -> None:
    assert ReportStates.waiting_for_file.state == "ReportStates:waiting_for_file"
    assert ReportStates.configuring.state == "ReportStates:configuring"
    assert ReportStates.generating.state == "ReportStates:generating"


def test_report_states_are_distinct() -> None:
    states = {
        ReportStates.waiting_for_file.state,
        ReportStates.configuring.state,
        ReportStates.generating.state,
    }
    assert len(states) == 3


# ---------------------------------------------------------------------------
# Главный экран настроек
# ---------------------------------------------------------------------------


def test_main_menu_returns_inline_keyboard() -> None:
    markup = main_menu_keyboard()
    assert isinstance(markup, InlineKeyboardMarkup)
    assert flat_buttons(markup)


def test_main_menu_contains_four_sections_and_generate_button() -> None:
    markup = main_menu_keyboard()

    for section, title in EXPECTED_SECTION_TITLES.items():
        button = button_by_callback(
            markup,
            f"{CALLBACK_SECTION_PREFIX}{section}",
        )
        assert button.text == title

    generate = button_by_callback(markup, CALLBACK_GENERATE)
    assert generate.text == "Сгенерировать отчёт"


def test_main_menu_callbacks_are_exactly_expected() -> None:
    markup = main_menu_keyboard()

    actual = {button.callback_data for button in flat_buttons(markup)}
    expected = {
        *(f"{CALLBACK_SECTION_PREFIX}{section}" for section in EXPECTED_SECTIONS),
        CALLBACK_GENERATE,
    }
    assert actual == expected


def test_main_menu_callbacks_are_unique() -> None:
    callbacks = [button.callback_data for button in flat_buttons(main_menu_keyboard())]
    assert len(callbacks) == len(set(callbacks))


def test_main_menu_generate_button_is_last() -> None:
    buttons = flat_buttons(main_menu_keyboard())
    assert buttons[-1].callback_data == CALLBACK_GENERATE


def test_main_menu_callbacks_fit_telegram_limit() -> None:
    for button in flat_buttons(main_menu_keyboard()):
        assert len(button.callback_data.encode("utf-8")) <= TELEGRAM_CALLBACK_LIMIT


def test_main_menu_returns_fresh_markup_on_each_call() -> None:
    first = main_menu_keyboard()
    second = main_menu_keyboard()
    assert first is not second
    assert first.inline_keyboard is not second.inline_keyboard


# ---------------------------------------------------------------------------
# Экран раздела
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("section", list(EXPECTED_SECTIONS))
def test_section_keyboard_returns_inline_keyboard(section: str) -> None:
    markup = section_keyboard(section, ReportConfig())
    assert isinstance(markup, InlineKeyboardMarkup)
    assert flat_buttons(markup)


@pytest.mark.parametrize("section", list(EXPECTED_SECTIONS))
def test_section_keyboard_contains_only_section_toggles_and_back(section: str) -> None:
    markup = section_keyboard(section, ReportConfig())

    expected_callbacks = {
        *(f"{CALLBACK_TOGGLE_PREFIX}{field}" for field in EXPECTED_SECTIONS[section]),
        CALLBACK_MAIN_MENU,
    }
    actual_callbacks = {button.callback_data for button in flat_buttons(markup)}
    assert actual_callbacks == expected_callbacks

    assert len(toggle_buttons(markup)) == len(EXPECTED_SECTIONS[section])
    assert len(flat_buttons(markup)) == len(EXPECTED_SECTIONS[section]) + 1


@pytest.mark.parametrize("section", list(EXPECTED_SECTIONS))
def test_section_keyboard_toggle_order_matches_config_order(section: str) -> None:
    markup = section_keyboard(section, ReportConfig())

    actual_fields = [
        button.callback_data[len(CALLBACK_TOGGLE_PREFIX) :]
        for button in toggle_buttons(markup)
    ]
    assert actual_fields == list(EXPECTED_SECTIONS[section])


@pytest.mark.parametrize("section", list(EXPECTED_SECTIONS))
def test_section_keyboard_has_back_button_last(section: str) -> None:
    buttons = flat_buttons(section_keyboard(section, ReportConfig()))
    back = buttons[-1]

    assert back.text == "Назад"
    assert back.callback_data == CALLBACK_MAIN_MENU


def test_section_keyboards_cover_every_report_config_field_once() -> None:
    seen: list[str] = []
    for section in EXPECTED_SECTIONS:
        for button in toggle_buttons(section_keyboard(section, ReportConfig())):
            seen.append(button.callback_data[len(CALLBACK_TOGGLE_PREFIX) :])

    assert sorted(seen) == sorted(ReportConfig.model_fields)
    assert len(seen) == len(set(seen))


@pytest.mark.parametrize("section", list(EXPECTED_SECTIONS))
def test_default_config_marks_every_toggle_as_enabled(section: str) -> None:
    markup = section_keyboard(section, ReportConfig())

    for button in toggle_buttons(markup):
        assert button.text.startswith(CHECKED_PREFIX)


@pytest.mark.parametrize(
    "field",
    list(FIELD_TO_SECTION),
    ids=list(FIELD_TO_SECTION),
)
def test_disabled_flag_renders_only_that_toggle_as_unchecked(field: str) -> None:
    section = FIELD_TO_SECTION[field]
    config = ReportConfig(**{field: False})
    markup = section_keyboard(section, config)

    for button in toggle_buttons(markup):
        current_field = button.callback_data[len(CALLBACK_TOGGLE_PREFIX) :]
        if current_field == field:
            assert button.text.startswith(UNCHECKED_PREFIX)
        else:
            assert button.text.startswith(CHECKED_PREFIX)


def test_all_disabled_flags_render_as_unchecked() -> None:
    config = ReportConfig(**{field: False for field in ReportConfig.model_fields})

    for section, fields in EXPECTED_SECTIONS.items():
        markup = section_keyboard(section, config)
        for field in fields:
            button = button_by_callback(
                markup,
                f"{CALLBACK_TOGGLE_PREFIX}{field}",
            )
            assert button.text.startswith(UNCHECKED_PREFIX)


@pytest.mark.parametrize("section", list(EXPECTED_SECTIONS))
def test_toggle_labels_have_non_empty_title_after_status(section: str) -> None:
    markup = section_keyboard(section, ReportConfig())

    for button in toggle_buttons(markup):
        assert _TOGGLE_TEXT_PATTERN.match(button.text), button.text

        prefix = CHECKED_PREFIX if button.text.startswith(CHECKED_PREFIX) else UNCHECKED_PREFIX
        assert button.text[len(prefix) :].strip()


@pytest.mark.parametrize("section", list(EXPECTED_SECTIONS))
def test_section_keyboard_callbacks_are_unique(section: str) -> None:
    callbacks = [
        button.callback_data
        for button in flat_buttons(section_keyboard(section, ReportConfig()))
    ]
    assert len(callbacks) == len(set(callbacks))


@pytest.mark.parametrize("section", list(EXPECTED_SECTIONS))
def test_section_keyboard_callbacks_fit_telegram_limit(section: str) -> None:
    for button in flat_buttons(section_keyboard(section, ReportConfig())):
        assert len(button.callback_data.encode("utf-8")) <= TELEGRAM_CALLBACK_LIMIT


def test_section_keyboard_does_not_mutate_config() -> None:
    config = ReportConfig(total_messages=False, top_words=False)
    before = config.model_dump()

    for section in EXPECTED_SECTIONS:
        section_keyboard(section, config)

    assert config.model_dump() == before


@pytest.mark.parametrize(
    "section",
    ["", "unknown", "Activity", "base", "lexis ", " settings:main"],
)
def test_unknown_section_raises_value_error(section: str) -> None:
    with pytest.raises(ValueError):
        section_keyboard(section, ReportConfig())
