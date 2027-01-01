"""Создание и изменение игры: диалог в личке и предпросмотр."""

from dataclasses import replace

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)

from app import texts
from app.domain.clock import Clock
from app.domain.terms import Draft, Terms, TermsProblem
from app.services.container import Services
from app.services.errors import Reason, Refusal
from app.services.people import ChatInfo, Person
from app.services.views import preview
from app.telegram import links
from app.telegram.card import card_text
from app.telegram.dialog import (
    FIRST_QUESTIONS,
    OTHER_DAY,
    QUESTIONS,
    AnswerButton,
    BadAnswer,
    DraftButton,
    TermButton,
    changeable,
    details,
    draft_keyboard,
    follow_ups,
    question_keyboard,
    terms_keyboard,
)
from app.telegram.manage import ManageButton, manage_keyboard
from app.telegram.middlewares import GROUPS
from app.telegram.replies import (
    CREATE_REQUEST,
    chat_of,
    choose_chat_keyboard,
    location_text,
    show,
)


class GameDialog(StatesGroup):
    question = State()  # бот ждёт ответа на вопрос из начала очереди
    ready = State()  # черновик полон, показан предпросмотр


async def game_from_anonymous(message: Message) -> None:
    await message.reply(texts.GAME_ANONYMOUS)


async def game_in_group(message: Message, bot: Bot, chat_info: ChatInfo) -> None:
    thread_id = message.message_thread_id if message.is_topic_message else None
    link = await links.bot_link(bot, links.create_payload(chat_info.code, thread_id))
    button = InlineKeyboardButton(text=texts.GAME_IN_GROUP_BUTTON, url=link)
    await message.reply(
        texts.GAME_IN_GROUP, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]])
    )


async def game_in_private(message: Message) -> None:
    await message.answer(texts.GAME_CHOOSE_CHAT, reply_markup=choose_chat_keyboard(CREATE_REQUEST))


async def chat_chosen(
    message: Message, state: FSMContext, services: Services, clock: Clock
) -> None:
    assert message.chat_shared is not None
    shared = message.chat_shared
    chat = await services.people.remember_chat(shared.chat_id, shared.title or "")
    await message.answer(
        texts.CHAT_CHOSEN.format(chat=texts.text(chat.title)), reply_markup=ReplyKeyboardRemove()
    )
    await _begin(message, state, clock, chat, None)


async def game_from_link(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    services: Services,
    clock: Clock,
) -> None:
    target = links.parse_create_payload(command.args or "")
    chat = None if target is None else await services.people.find_chat(target.chat_code)
    if target is None or chat is None:
        raise Refusal(Reason.CHAT_NOT_FOUND)
    await _begin(message, state, clock, chat, target.thread_id)


async def _begin(
    message: Message, state: FSMContext, clock: Clock, chat: ChatInfo, thread_id: int | None
) -> None:
    await state.set_data(
        {
            "chat_code": chat.code,
            "thread_id": thread_id,
            "draft": Draft().to_dict(),
            "queue": FIRST_QUESTIONS,
        }
    )
    await _ask(message, state, clock)


async def edit_game(
    callback: CallbackQuery,
    callback_data: ManageButton,
    state: FSMContext,
    services: Services,
    person: Person,
    clock: Clock,
    bot: Bot,
) -> None:
    """Тот же диалог, но с уже опубликованной игрой.

    «Изменить» предлагает выбрать условие, «Другой день» сразу спрашивает новый день.
    """
    if chat_of(callback) != callback.from_user.id:
        # Автора упомянули в группе, потому что личка была закрыта. Вопросы задаём только там
        view = await services.games.managed(callback_data.game_id, person.id)
        await callback.answer(url=await links.bot_link(bot, links.GAME + view.code))
        return
    terms = await services.games.terms(callback_data.game_id, person.id)
    draft = Draft.from_terms(terms)
    only_day = callback_data.action == "day"
    await state.set_state(GameDialog.ready)
    await state.set_data(
        {
            "game_id": callback_data.game_id,
            "before": draft.to_dict(),
            "draft": draft.to_dict(),
            "queue": ["day"] if only_day else [],
        }
    )
    if only_day:
        await _ask(callback, state, clock)
        return
    await show(callback, texts.CHOOSE_TERM, terms_keyboard(changeable(draft, published=True)))


async def answer_button(
    callback: CallbackQuery,
    callback_data: AnswerButton,
    state: FSMContext,
    services: Services,
    person: Person,
    clock: Clock,
) -> None:
    queue: list[str] = (await state.get_data()).get("queue", [])
    if await state.get_state() != GameDialog.question.state or queue[0] != callback_data.question:
        await callback.answer(texts.OLD_QUESTION)
        return
    if callback_data.question == "start" and callback_data.value == OTHER_DAY:
        await state.update_data(queue=["day", *queue])
        await _ask(callback, state, clock)
        return
    await _accept(callback, callback_data.value, state, services, person, clock)


async def answer_text(
    message: Message, state: FSMContext, services: Services, person: Person, clock: Clock
) -> None:
    await _accept(message, message.text or "", state, services, person, clock)


async def answer_location(
    message: Message, state: FSMContext, services: Services, person: Person, clock: Clock
) -> None:
    """Геопозиция отвечает только на вопрос о точке на карте."""
    assert message.location is not None
    if (await state.get_data())["queue"][0] != "map_point":
        await _ask(message, state, clock)
        return
    await _accept(message, location_text(message.location), state, services, person, clock)


async def _accept(
    event: Message | CallbackQuery,
    answer: str,
    state: FSMContext,
    services: Services,
    person: Person,
    clock: Clock,
) -> None:
    """Записывает ответ и переходит к следующему вопросу или к предпросмотру."""
    data = await state.get_data()
    question, *queue = data["queue"]
    try:
        draft = QUESTIONS[question].read(Draft.from_dict(data["draft"]), answer, clock.now())
    except BadAnswer as error:
        await _ask(event, state, clock, problem=str(error))
        return
    queue = [*follow_ups(question, draft), *queue]
    await state.update_data(draft=draft.to_dict(), queue=queue)
    if queue:
        await _ask(event, state, clock)
        return
    terms, before = draft.terms(), _before(data)
    problem = terms.problem(clock.now(), before)
    if problem is not None:
        await _ask_again(event, state, clock, Reason(problem))
        return
    await _show_ready(event, state, services, person)


async def _ask(
    event: Message | CallbackQuery, state: FSMContext, clock: Clock, problem: str = ""
) -> None:
    data = await state.get_data()
    draft, question = Draft.from_dict(data["draft"]), data["queue"][0]
    await state.set_state(GameDialog.question)
    text = QUESTIONS[question].text(draft, clock.now())
    await show(
        event,
        f"{problem}\n\n{text}" if problem else text,
        question_keyboard(question, draft, clock.now()),
    )


async def _ask_again(
    event: Message | CallbackQuery, state: FSMContext, clock: Clock, reason: Reason
) -> None:
    """Условия не подходят: объясняем почему и повторяем нужный вопрос."""
    question = "max_players" if reason is Reason(TermsProblem.MIN_ABOVE_MAX) else "start"
    await state.update_data(queue=[question])
    await _ask(event, state, clock, problem=texts.REFUSALS[reason])


async def _show_ready(
    event: Message | CallbackQuery, state: FSMContext, services: Services, person: Person
) -> None:
    data = await state.get_data()
    terms, before = Draft.from_dict(data["draft"]).terms(), _before(data)
    await state.set_state(GameDialog.ready)
    if before is None:
        text = card_text(preview(terms), above=texts.PREVIEW)
    else:
        changes = terms.changed_from(before)
        view = await services.games.managed(data["game_id"], person.id)
        previous = {term: getattr(before, term) for term in changes}
        view = replace(view, previous=previous, **changes)
        text = card_text(view, above=texts.PREVIEW_CHANGED)
    await show(event, text, draft_keyboard(published=before is not None, map_point=terms.map_point))


async def draft_button(
    callback: CallbackQuery,
    callback_data: DraftButton,
    state: FSMContext,
    services: Services,
    person: Person,
    clock: Clock,
) -> None:
    data = await state.get_data()
    if await state.get_state() != GameDialog.ready.state:
        await callback.answer(texts.OLD_QUESTION)
        return
    draft, is_published = Draft.from_dict(data["draft"]), "game_id" in data
    match callback_data.action:
        case "show":
            await _show_ready(callback, state, services, person)
        case "details":
            await show(callback, texts.CHOOSE_DETAIL, terms_keyboard(details(draft)))
        case "change":
            terms = changeable(draft, published=is_published)
            await show(callback, texts.CHOOSE_TERM, terms_keyboard(terms))
        case "drop":
            await state.clear()
            dropped = texts.CHANGES_DROPPED if is_published else texts.DRAFT_DROPPED
            await show(callback, dropped)
        case "publish" | "save":
            try:
                await _finish(callback, state, services, person, clock)
            except Refusal as refusal:
                if refusal.reason not in (Reason.START_IN_PAST, Reason.WINDOW_TOO_SOON):
                    raise
                await _ask_again(callback, state, clock, refusal.reason)


async def _finish(
    callback: CallbackQuery,
    state: FSMContext,
    services: Services,
    person: Person,
    clock: Clock,
) -> None:
    data = await state.get_data()
    terms, before = Draft.from_dict(data["draft"]).terms(), _before(data)
    if before is not None:
        view = await services.games.change(data["game_id"], person.id, before, terms)
        await state.clear()
        await show(callback, texts.CHANGES_SAVED, manage_keyboard(view, clock.now()))
        return
    game = await services.games.create(person.id, data["chat_code"], data["thread_id"], terms)
    await state.clear()
    view = await services.games.managed(game.id, person.id)
    text = texts.PUBLISHED.format(chat=texts.text(game.chat_title))
    await show(callback, text, manage_keyboard(view, clock.now()))


async def term_button(
    callback: CallbackQuery, callback_data: TermButton, state: FSMContext, clock: Clock
) -> None:
    if await state.get_state() != GameDialog.ready.state or callback_data.term not in QUESTIONS:
        await callback.answer(texts.OLD_QUESTION)
        return
    await state.update_data(queue=[callback_data.term])
    await _ask(callback, state, clock)


def _before(data: dict[str, dict[str, str]]) -> Terms | None:
    """Условия опубликованной игры на момент, когда автор начал её менять."""
    return Draft.from_dict(data["before"]).terms() if "before" in data else None


def create_router() -> Router:
    router = Router(name="creation")
    in_group, in_private = F.chat.type.in_(GROUPS), F.chat.type == "private"
    router.message.register(game_from_anonymous, Command("creategame"), in_group, F.sender_chat)
    router.message.register(game_in_group, Command("creategame"), in_group)
    router.message.register(game_in_private, Command("creategame"), in_private)
    router.message.register(chat_chosen, in_private, F.chat_shared.request_id == CREATE_REQUEST)
    router.message.register(
        game_from_link,
        CommandStart(deep_link=True, magic=F.args.startswith(links.CREATE)),
        in_private,
    )
    router.message.register(
        answer_text, StateFilter(GameDialog.question), in_private, F.text, ~F.text.startswith("/")
    )
    router.message.register(
        answer_location, StateFilter(GameDialog.question), in_private, F.location
    )
    router.callback_query.register(answer_button, AnswerButton.filter())
    router.callback_query.register(draft_button, DraftButton.filter())
    router.callback_query.register(term_button, TermButton.filter())
    router.callback_query.register(edit_game, ManageButton.filter(F.action.in_({"edit", "day"})))
    return router
