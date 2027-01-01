"""Бронь поля: «Бронирую я», ввод места, времени и цены, отказ."""

from datetime import datetime, time
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from app import config, texts
from app.domain import schedule
from app.domain.money import share
from app.domain.parsing import clean_text, parse_map_point, parse_price, parse_time
from app.services.booking import BookedField
from app.services.container import Services
from app.services.errors import Reason, Refusal
from app.services.people import Person
from app.services.views import GameView
from app.telegram import card, links
from app.telegram.booking import (
    BookingButton,
    ask_place_text,
    booking_keyboard,
    map_point_keyboard,
    ready_keyboard,
    ready_text,
)
from app.telegram.card import CardButton, GiveUpButton, wanted
from app.telegram.replies import chat_of, location_text, press_of, show


class BookingDialog(StatesGroup):
    place = State()
    start = State()
    price = State()
    ready = State()
    end = State()
    map_point = State()


async def reserve(
    callback: CallbackQuery,
    callback_data: CardButton,
    bot: Bot,
    state: FSMContext,
    services: Services,
    person: Person,
) -> None:
    """Закрепляет бронь. Поле вводится в личке, из группы туда ведёт ссылка."""
    view = await services.booking.reserve(press_of(callback, callback_data, person))
    if chat_of(callback) != callback.from_user.id:
        await callback.answer(url=await links.bot_link(bot, links.BOOK + view.code))
        return
    assert isinstance(callback.message, Message)
    await callback.answer()
    await _begin(callback.message, state, view)


async def continue_in_private(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    services: Services,
    person: Person,
) -> None:
    code = (command.args or "").removeprefix(links.BOOK)
    await _begin(message, state, await services.booking.reserved(code, person.id))


async def _begin(message: Message, state: FSMContext, view: GameView) -> None:
    assert view.window_start is not None and view.window_end is not None
    await state.set_state(BookingDialog.place)
    await state.set_data(
        {
            "game_id": view.id,
            "people": view.people,
            "window": wanted(view),
            "window_start": view.window_start.isoformat(),
            "window_end": view.window_end.isoformat(),
        }
    )
    await message.answer(ask_place_text(view), reply_markup=booking_keyboard(view.id))


async def read_place(message: Message, state: FSMContext) -> None:
    place = clean_text(message.text or "", config.MAX_PLACE_LENGTH)
    if place is None:
        await message.answer(texts.too_long(config.MAX_PLACE_LENGTH))
        return
    data = await state.update_data(place=place)
    if "price" in data:
        await _show_ready(message, state)
        return
    await state.set_state(BookingDialog.start)
    await message.answer(texts.BOOKING_ASK_START.format(window=data["window"]))


async def read_start(message: Message, state: FSMContext) -> None:
    start = parse_time(message.text or "")
    if start is None:
        await message.answer(texts.BAD_TIME)
        return
    data = await state.update_data(start=start.isoformat())
    if "price" in data:
        await _show_ready(message, state)
        return
    await state.set_state(BookingDialog.price)
    await message.answer(texts.ASK_FIELD_PRICE)


async def read_price(message: Message, state: FSMContext) -> None:
    price = parse_price(message.text or "")
    if price is None:
        await message.answer(texts.BAD_PRICE)
        return
    await state.update_data(price=price)
    await _show_ready(message, state)


async def ask_end(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != BookingDialog.ready.state:
        await callback.answer(texts.OLD_QUESTION)
        return
    await state.set_state(BookingDialog.end)
    await show(callback, texts.ASK_END)


async def read_end(message: Message, state: FSMContext) -> None:
    end = parse_time(message.text or "")
    if end is None:
        await message.answer(texts.BAD_TIME)
        return
    await state.update_data(end=end.isoformat())
    await _show_ready(message, state)


async def ask_map_point(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != BookingDialog.ready.state:
        await callback.answer(texts.OLD_QUESTION)
        return
    await state.set_state(BookingDialog.map_point)
    await show(callback, texts.ASK_MAP_POINT, map_point_keyboard())


async def read_map_point(message: Message, state: FSMContext) -> None:
    answer = location_text(message.location) if message.location else message.text or ""
    point = parse_map_point(answer)
    if point is None:
        await message.answer(texts.BAD_MAP_POINT, reply_markup=map_point_keyboard())
        return
    await state.update_data(map_point=point)
    await _show_ready(message, state)


async def skip_map_point(callback: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != BookingDialog.map_point.state:
        await callback.answer(texts.OLD_QUESTION)
        return
    assert isinstance(callback.message, Message)
    await state.update_data(map_point=None)
    await callback.answer()
    await _show_ready(callback.message, state)


async def _show_ready(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    booked = _booked(data)
    await state.set_state(BookingDialog.ready)
    await message.answer(
        ready_text(booked, share(booked.field_price, data["people"])),
        reply_markup=ready_keyboard(data["game_id"], booked.map_point),
    )


async def save(
    callback: CallbackQuery, state: FSMContext, services: Services, person: Person
) -> None:
    if await state.get_state() != BookingDialog.ready.state:
        await callback.answer(texts.OLD_QUESTION)
        return
    data = await state.get_data()
    try:
        view = await services.booking.complete(data["game_id"], person.id, _booked(data))
    except Refusal as refusal:
        if refusal.reason is Reason.START_IN_PAST:
            await state.set_state(BookingDialog.start)
            await show(callback, texts.REFUSALS[refusal.reason])
            return
        await state.clear()
        raise
    await state.clear()
    await show(callback, texts.BOOKING_SAVED, booking_keyboard(view.id))


async def give_up(
    callback: CallbackQuery,
    callback_data: GiveUpButton,
    state: FSMContext,
    services: Services,
    person: Person,
) -> None:
    await services.booking.give_up(callback_data.game_id, person.id)
    if await state.get_state() in BookingDialog:
        await state.clear()
    await show(callback, texts.BOOKING_GIVEN_UP, InlineKeyboardMarkup(inline_keyboard=[]))


async def not_suitable(
    callback: CallbackQuery, callback_data: CardButton, services: Services, person: Person
) -> None:
    await services.booking.object(press_of(callback, callback_data, person))
    await callback.answer(texts.OBJECTED)


def _booked(data: dict[str, Any]) -> BookedField:
    starts_at = schedule.start_in_window(
        datetime.fromisoformat(data["window_start"]),
        datetime.fromisoformat(data["window_end"]),
        time.fromisoformat(data["start"]),
    )
    end = data.get("end")
    return BookedField(
        place=data["place"],
        starts_at=starts_at,
        ends_at=None if end is None else schedule.end_after(starts_at, time.fromisoformat(end)),
        field_price=data["price"],
        map_point=data.get("map_point"),
    )


def create_router() -> Router:
    router = Router(name="booking")
    in_private = F.chat.type == "private"
    is_answer = F.text & ~F.text.startswith("/")
    router.callback_query.register(reserve, CardButton.filter(F.action == card.BOOK))
    router.callback_query.register(not_suitable, CardButton.filter(F.action == card.OBJECT))
    router.callback_query.register(give_up, GiveUpButton.filter())
    router.callback_query.register(save, BookingButton.filter(F.action == "save"))
    router.callback_query.register(ask_end, BookingButton.filter(F.action == "end"))
    router.callback_query.register(ask_map_point, BookingButton.filter(F.action == "point"))
    router.callback_query.register(skip_map_point, BookingButton.filter(F.action == "no_point"))
    router.message.register(
        continue_in_private,
        CommandStart(deep_link=True, magic=F.args.startswith(links.BOOK)),
        in_private,
    )
    router.message.register(read_place, StateFilter(BookingDialog.place), in_private, is_answer)
    router.message.register(read_start, StateFilter(BookingDialog.start), in_private, is_answer)
    router.message.register(read_price, StateFilter(BookingDialog.price), in_private, is_answer)
    router.message.register(read_end, StateFilter(BookingDialog.end), in_private, is_answer)
    router.message.register(
        read_map_point, StateFilter(BookingDialog.map_point), in_private, is_answer | F.location
    )
    return router
