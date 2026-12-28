"""Отметка явки автором."""

from aiogram import Router
from aiogram.types import CallbackQuery

from app import texts
from app.services.container import Services
from app.services.people import Person
from app.telegram.attendance import AttendanceDoneButton, CameButton, attendance_keyboard
from app.telegram.card import when
from app.telegram.replies import show


async def toggle(
    callback: CallbackQuery, callback_data: CameButton, services: Services, person: Person
) -> None:
    view = await services.attendance.toggle(callback_data.signup_id, person.id)
    await show(callback, texts.ATTENDANCE.format(when=when(view)), attendance_keyboard(view))


async def done(
    callback: CallbackQuery,
    callback_data: AttendanceDoneButton,
    services: Services,
    person: Person,
) -> None:
    await services.attendance.close(callback_data.game_id, person.id)
    await show(callback, texts.ATTENDANCE_SAVED)


def create_router() -> Router:
    router = Router(name="attendance")
    router.callback_query.register(toggle, CameButton.filter())
    router.callback_query.register(done, AttendanceDoneButton.filter())
    return router
