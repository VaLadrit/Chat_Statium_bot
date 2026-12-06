"""Генерация визуальных карточек отчёта через Matplotlib."""

from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from core.models import OverallStats, ParticipantStats

_BACKGROUND = "#10141c"
_FOREGROUND = "#f5f7fa"
_MUTED = "#9aa4b2"
_ACCENT = "#5b8cff"

_WEEKDAY_LABELS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
_HOUR_LABELS = tuple(f"{hour:02d}" for hour in range(24))


class ChatVisualizer:
    """Рисует титульную карточку и тепловую карту активности."""

    def title_participants(
        self,
        stats: OverallStats,
    ) -> tuple[ParticipantStats, ParticipantStats]:
        """Возвращает участников в порядке «слева, справа».

        Слева — участник с большим числом символов. При равенстве сохраняется
        исходный порядок (запросивший отчёт — первым).
        """
        left, right = stats.participants
        if right.total_characters > left.total_characters:
            return right, left
        return left, right

    def render_title_card(self, stats: OverallStats) -> io.BytesIO:
        """Сохраняет титульную карточку в PNG-буфер."""
        left, right = self.title_participants(stats)
        figure = self._create_figure(figsize=(12, 6))
        figure.text(
            0.5,
            0.84,
            "СТАТИСТИКА ЧАТА",
            ha="center",
            va="center",
            color=_FOREGROUND,
            fontsize=32,
            fontweight="bold",
        )

        for x, participant in ((0.25, left), (0.75, right)):
            figure.text(
                x,
                0.55,
                participant.display_name,
                ha="center",
                va="center",
                color=_FOREGROUND,
                fontsize=24,
                fontweight="bold",
            )
            figure.text(
                x,
                0.38,
                f"{participant.total_words:,}",
                ha="center",
                va="center",
                color=_ACCENT,
                fontsize=52,
                fontweight="bold",
            )
            figure.text(
                x,
                0.27,
                "слов",
                ha="center",
                va="center",
                color=_MUTED,
                fontsize=16,
            )

        return self._save_png(figure)

    def render_heatmap(self, stats: OverallStats) -> io.BytesIO:
        """Сохраняет тепловую карту активности 7x24 в PNG-буфер."""
        matrix = np.asarray(stats.heatmap_matrix, dtype=int)
        figure = self._create_figure(figsize=(14, 6))
        axes = figure.add_subplot(1, 1, 1)
        axes.set_facecolor(_BACKGROUND)

        color_max = max(1, int(matrix.max())) if matrix.size else 1
        image = axes.imshow(
            matrix,
            aspect="auto",
            cmap="Blues",
            vmin=0,
            vmax=color_max,
        )

        axes.set_xticks(range(len(_HOUR_LABELS)))
        axes.set_xticklabels(_HOUR_LABELS, color=_MUTED, fontsize=8)
        axes.set_yticks(range(len(_WEEKDAY_LABELS)))
        axes.set_yticklabels(_WEEKDAY_LABELS, color=_MUTED, fontsize=11)
        axes.set_xlabel("Час", color=_MUTED, fontsize=12)
        axes.set_ylabel("День недели", color=_MUTED, fontsize=12)
        axes.set_title(
            "АКТИВНОСТЬ ПО ДНЯМ И ЧАСАМ",
            color=_FOREGROUND,
            fontsize=20,
            pad=16,
        )
        axes.tick_params(colors=_MUTED)
        for spine in axes.spines.values():
            spine.set_color(_MUTED)

        colorbar = figure.colorbar(image, ax=axes, pad=0.02)
        colorbar.set_label("Сообщений", color=_MUTED, fontsize=12)
        colorbar.ax.tick_params(colors=_MUTED)

        figure.tight_layout()
        return self._save_png(figure)

    @staticmethod
    def _create_figure(figsize: tuple[float, float]) -> Figure:
        figure = Figure(figsize=figsize, dpi=150, facecolor=_BACKGROUND)
        FigureCanvasAgg(figure)
        return figure

    @staticmethod
    def _save_png(figure: Figure) -> io.BytesIO:
        buffer = io.BytesIO()
        figure.savefig(buffer, format="png", facecolor=figure.get_facecolor())
        buffer.seek(0)
        return buffer
