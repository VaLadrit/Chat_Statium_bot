"""FSM-состояния сценария формирования отчёта."""

from aiogram.fsm.state import State, StatesGroup


class ReportStates(StatesGroup):
    """Состояния диалога: ожидание файла, настройка, генерация."""

    waiting_for_file = State()
    configuring = State()
    generating = State()
