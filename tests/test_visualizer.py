"""Тесты генератора визуальных карточек (этап 5).

Контракт модуля ``core.visualizer`` (фиксируется тестами, реализации пока нет):

- ``ChatVisualizer()`` — генератор двух PNG-изображений;
- ``render_title_card(stats)`` и ``render_heatmap(stats)`` принимают
  ``OverallStats`` и возвращают ``io.BytesIO`` с валидным PNG, позиция
  которого сброшена в начало (буфер готов к отправке в Telegram);
- ``title_participants(stats)`` возвращает пару ``(левый, правый)``:
  слева — участник с большим ``total_characters``, при равенстве сохраняется
  исходный порядок участников (запросивший отчёт — первым);
- heatmap отрисовывает матрицу ``stats.heatmap_matrix`` размером 7x24
  (Пн..Вс по строкам, 00..23 по столбцам) с подписями осей;
- генерация использует headless-бэкенд ``Agg`` и не изменяет входные данные;
- нулевые показатели и диалог из одного сообщения не являются ошибкой.

На этапе Red реализации ``core.visualizer`` ещё нет, поэтому модуль ожидаемо
падает уже на импорте.
"""

from __future__ import annotations

import io
from typing import Iterator

import matplotlib
import matplotlib.figure
import numpy as np
import pytest
from matplotlib.text import Text

from core.models import OverallStats, ParticipantStats
from core.visualizer import ChatVisualizer

ALICE_ID = "user1001"
ALICE_NAME = "Алиса"
BOB_ID = "user1002"
BOB_NAME = "Боб"

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_IEND = b"IEND\xaeB`\x82"
WEEKDAY_LABELS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
HOUR_LABELS = [f"{hour:02d}" for hour in range(24)]


def make_stats(
    *,
    alice_chars: int = 100,
    bob_chars: int = 50,
    alice_words: int = 20,
    bob_words: int = 10,
    alice_messages: int = 2,
    bob_messages: int = 1,
    alice_name: str = ALICE_NAME,
    bob_name: str = BOB_NAME,
    alice_requester: bool = True,
    heatmap: list[list[int]] | None = None,
) -> OverallStats:
    """Собирает ``OverallStats`` для тестов визуализатора."""
    if heatmap is None:
        heatmap = [[0] * 24 for _ in range(7)]

    participants = [
        ParticipantStats(
            user_id=ALICE_ID,
            display_name=alice_name,
            is_requester=alice_requester,
            total_messages=alice_messages,
            total_characters=alice_chars,
            total_words=alice_words,
        ),
        ParticipantStats(
            user_id=BOB_ID,
            display_name=bob_name,
            is_requester=not alice_requester,
            total_messages=bob_messages,
            total_characters=bob_chars,
            total_words=bob_words,
        ),
    ]
    return OverallStats(
        participants=participants,
        heatmap_matrix=heatmap,
        words_by_weekday={
            weekday: {ALICE_ID: 0, BOB_ID: 0} for weekday in range(7)
        },
        words_by_hour={hour: {ALICE_ID: 0, BOB_ID: 0} for hour in range(24)},
    )


def assert_png_buffer(buffer: io.BytesIO) -> bytes:
    """Проверяет, что буфер содержит валидный PNG и готов к чтению."""
    assert isinstance(buffer, io.BytesIO)
    assert buffer.tell() == 0, "буфер должен быть сброшен в начало"

    payload = buffer.getvalue()
    assert payload.startswith(PNG_SIGNATURE)
    # Первый chunk PNG обязан быть IHDR с ненулевыми размерами.
    assert payload[12:16] == b"IHDR"
    width = int.from_bytes(payload[16:20], "big")
    height = int.from_bytes(payload[20:24], "big")
    assert width > 0
    assert height > 0
    assert payload.endswith(PNG_IEND)
    return payload


def capture_saved_figures(
    monkeypatch: pytest.MonkeyPatch,
) -> list[matplotlib.figure.Figure]:
    """Перехватывает фигуры, которые визуализатор сохраняет в буфер."""
    figures: list[matplotlib.figure.Figure] = []
    original_savefig = matplotlib.figure.Figure.savefig

    def savefig_spy(
        self: matplotlib.figure.Figure,
        *args: object,
        **kwargs: object,
    ) -> object:
        figures.append(self)
        return original_savefig(self, *args, **kwargs)

    monkeypatch.setattr(matplotlib.figure.Figure, "savefig", savefig_spy)
    return figures


def iter_figure_texts(fig: matplotlib.figure.Figure) -> Iterator[Text]:
    """Перебирает все текстовые элементы фигуры и её осей."""
    yield from fig.texts
    for axes in fig.axes:
        yield from axes.texts


def text_display_x(fig: matplotlib.figure.Figure, needle: str) -> float:
    """Возвращает X-координату текста в пикселях (независимо от системы координат)."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for text in iter_figure_texts(fig):
        if needle in text.get_text():
            return float(text.get_window_extent(renderer).x0)
    raise AssertionError(f"Текст {needle!r} не найден на изображении")


def find_heatmap_array(
    fig: matplotlib.figure.Figure,
) -> tuple[matplotlib.axes.Axes, np.ndarray]:
    """Находит слой тепловой карты 7x24 среди осей фигуры."""
    for axes in fig.axes:
        for image in axes.images:
            array = np.asarray(image.get_array())
            if array.shape == (7, 24):
                return axes, array
        for collection in axes.collections:
            array = np.asarray(collection.get_array())
            if array.size == 7 * 24:
                return axes, array.reshape(7, 24)
    raise AssertionError("На изображении не найден слой тепловой карты 7x24")


@pytest.fixture
def visualizer() -> ChatVisualizer:
    return ChatVisualizer()


# ---------------------------------------------------------------------------
# Общий контракт и headless-бэкенд
# ---------------------------------------------------------------------------


def test_visualizer_uses_headless_agg_backend() -> None:
    assert matplotlib.get_backend().lower() == "agg"


def test_title_card_returns_valid_png_bytesio(visualizer: ChatVisualizer) -> None:
    buffer = visualizer.render_title_card(make_stats())

    assert_png_buffer(buffer)


def test_heatmap_returns_valid_png_bytesio(visualizer: ChatVisualizer) -> None:
    buffer = visualizer.render_heatmap(make_stats())

    assert_png_buffer(buffer)


def test_each_render_returns_a_new_buffer(visualizer: ChatVisualizer) -> None:
    stats = make_stats()

    first_title = visualizer.render_title_card(stats)
    first_heatmap = visualizer.render_heatmap(stats)

    assert first_title is not first_heatmap
    assert_png_buffer(first_title)
    assert_png_buffer(first_heatmap)


# ---------------------------------------------------------------------------
# Титульная карточка: порядок участников
# ---------------------------------------------------------------------------


def test_title_participants_puts_more_characters_on_left(
    visualizer: ChatVisualizer,
) -> None:
    stats = make_stats(alice_chars=10, bob_chars=500)

    left, right = visualizer.title_participants(stats)

    assert left.user_id == BOB_ID
    assert right.user_id == ALICE_ID
    assert left.total_characters > right.total_characters


def test_title_participants_keeps_input_order_on_equal_characters(
    visualizer: ChatVisualizer,
) -> None:
    stats = make_stats(alice_chars=100, bob_chars=100)

    left, right = visualizer.title_participants(stats)

    assert [left.user_id, right.user_id] == [ALICE_ID, BOB_ID]


def test_title_participants_ignores_requester_flag_for_ordering(
    visualizer: ChatVisualizer,
) -> None:
    # Запросившая отчёт Алиса пишет меньше Боба — слева всё равно Боб.
    stats = make_stats(alice_chars=5, bob_chars=900, alice_requester=True)

    left, right = visualizer.title_participants(stats)

    assert left.user_id == BOB_ID
    assert left.is_requester is False
    assert right.user_id == ALICE_ID
    assert right.is_requester is True


def test_title_card_draws_more_active_participant_on_left(
    monkeypatch: pytest.MonkeyPatch,
    visualizer: ChatVisualizer,
) -> None:
    stats = make_stats(alice_chars=10, bob_chars=500)
    figures = capture_saved_figures(monkeypatch)

    visualizer.render_title_card(stats)

    assert len(figures) == 1
    alice_x = text_display_x(figures[0], ALICE_NAME)
    bob_x = text_display_x(figures[0], BOB_NAME)
    assert bob_x < alice_x


def test_title_card_contains_both_participant_names(
    monkeypatch: pytest.MonkeyPatch,
    visualizer: ChatVisualizer,
) -> None:
    figures = capture_saved_figures(monkeypatch)

    visualizer.render_title_card(make_stats())

    assert len(figures) == 1
    texts = "\n".join(text.get_text() for text in iter_figure_texts(figures[0]))
    assert ALICE_NAME in texts
    assert BOB_NAME in texts


# ---------------------------------------------------------------------------
# Тепловая карта: сетка 7x24 и подписи
# ---------------------------------------------------------------------------


def test_heatmap_renders_full_7x24_matrix(
    monkeypatch: pytest.MonkeyPatch,
    visualizer: ChatVisualizer,
) -> None:
    matrix = [
        [weekday * 24 + hour for hour in range(24)]
        for weekday in range(7)
    ]
    stats = make_stats(heatmap=matrix)
    figures = capture_saved_figures(monkeypatch)

    visualizer.render_heatmap(stats)

    assert len(figures) == 1
    _, array = find_heatmap_array(figures[0])
    assert array.shape == (7, 24)
    assert array.tolist() == matrix


def test_heatmap_has_weekday_and_hour_axis_labels(
    monkeypatch: pytest.MonkeyPatch,
    visualizer: ChatVisualizer,
) -> None:
    matrix = [[0] * 24 for _ in range(7)]
    matrix[0][9] = 1
    figures = capture_saved_figures(monkeypatch)

    visualizer.render_heatmap(make_stats(heatmap=matrix))

    assert len(figures) == 1
    axes, _ = find_heatmap_array(figures[0])
    figures[0].canvas.draw()
    assert [tick.get_text() for tick in axes.get_xticklabels()] == HOUR_LABELS
    assert [tick.get_text() for tick in axes.get_yticklabels()] == WEEKDAY_LABELS


# ---------------------------------------------------------------------------
# Нулевые данные и граничные случаи
# ---------------------------------------------------------------------------


def test_visualizer_handles_completely_empty_stats(
    visualizer: ChatVisualizer,
) -> None:
    stats = make_stats(
        alice_chars=0,
        bob_chars=0,
        alice_words=0,
        bob_words=0,
        alice_messages=0,
        bob_messages=0,
    )

    assert_png_buffer(visualizer.render_title_card(stats))
    assert_png_buffer(visualizer.render_heatmap(stats))


def test_title_participants_keeps_input_order_when_both_are_empty(
    visualizer: ChatVisualizer,
) -> None:
    stats = make_stats(alice_chars=0, bob_chars=0)

    left, right = visualizer.title_participants(stats)

    assert [left.user_id, right.user_id] == [ALICE_ID, BOB_ID]


def test_visualizer_handles_participant_without_messages(
    visualizer: ChatVisualizer,
) -> None:
    stats = make_stats(
        alice_chars=25,
        bob_chars=0,
        alice_words=4,
        bob_words=0,
        alice_messages=1,
        bob_messages=0,
    )

    assert_png_buffer(visualizer.render_title_card(stats))
    assert_png_buffer(visualizer.render_heatmap(stats))


def test_heatmap_handles_single_message_matrix(
    monkeypatch: pytest.MonkeyPatch,
    visualizer: ChatVisualizer,
) -> None:
    matrix = [[0] * 24 for _ in range(7)]
    matrix[3][17] = 1
    stats = make_stats(heatmap=matrix)
    figures = capture_saved_figures(monkeypatch)

    buffer = visualizer.render_heatmap(stats)

    assert_png_buffer(buffer)
    assert len(figures) == 1
    _, array = find_heatmap_array(figures[0])
    assert array.sum() == 1
    assert array[3][17] == 1


def test_visualizer_handles_long_display_names(
    visualizer: ChatVisualizer,
) -> None:
    stats = make_stats(
        alice_name="Алиса" * 20,
        bob_name="Боб" * 30,
    )

    assert_png_buffer(visualizer.render_title_card(stats))


def test_rendering_does_not_mutate_stats(visualizer: ChatVisualizer) -> None:
    matrix = [[0] * 24 for _ in range(7)]
    matrix[1][2] = 5
    stats = make_stats(heatmap=matrix)
    before = stats.model_dump()

    visualizer.render_title_card(stats)
    visualizer.render_heatmap(stats)

    assert stats.model_dump() == before
