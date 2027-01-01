"""Все тексты бота. Пользовательский текст перед вставкой в разметку экранируется."""

from datetime import date, datetime
from html import escape

from app import config
from app.domain.plural import count
from app.domain.schedule import to_local
from app.domain.status import GameStatus
from app.services.errors import Reason
from app.services.signups import Outcome, Reply

WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)

# Общие части


def short_name(value: str) -> str:
    """Имя без переносов и не длиннее разумного. Для кнопок: там разметки нет."""
    clean = " ".join(value.split()) or "Без имени"
    return clean if len(clean) <= 40 else clean[:39] + "…"


def name(value: str) -> str:
    """Имя для вставки в разметку."""
    return escape(short_name(value), quote=False)


def text(value: str) -> str:
    return escape(value, quote=False)


def day(value: date) -> str:
    return f"{WEEKDAYS[value.weekday()]}, {short_day(value)}"


def short_day(value: date) -> str:
    return f"{value.day} {MONTHS[value.month - 1]}"


def day_button(value: date, today: date) -> str:
    """Коротко, чтобы две кнопки помещались в ряд: «Сегодня», «сб, 16 янв»."""
    near = {0: "Сегодня", 1: "Завтра"}.get((value - today).days)
    return near or f"{WEEKDAYS[value.weekday()]}, {value.day} {MONTHS[value.month - 1][:3]}"


def clock_time(moment: datetime) -> str:
    return f"{to_local(moment):%H:%M}"


def moment(value: datetime) -> str:
    return f"{day(to_local(value).date())}, {clock_time(value)}"


def window(start: datetime, end: datetime) -> str:
    return f"{day(to_local(start).date())}, {clock_time(start)}–{clock_time(end)}"


def money(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₸"


# Команды

START = (
    "⚽ Привет! Я {name}, собираю футбол сразу в нескольких чатах.\n\n"
    "➕ Новая игра: /creategame\n"
    "📅 Твои игры: /activegames\n\n"
    "👥 Добавь меня в свой чат, и карточка игры появится там.\n"
    "🔒 Что я храню: /privacy"
)
GREETING = (
    "⚽ Привет! Собираю людей на футбол.\n\n"
    "➕ Новая игра: /creategame@{username}\n"
    "✅ Записаться: кнопка под карточкой"
)
PRIVACY = (
    "🔒 Храню Telegram ID, имя, username и записи на игры. Сообщения из чатов не сохраняю.\n\n"
    "👀 Имя видят во всех чатах, где есть карточка игры.\n\n"
    "🗑 Удалить данные: /delete_me"
)
DELETE_QUESTION = (
    "🗑 Удалить твои данные? Записи на игры снимутся, а игры, которые собираешь ты, отменятся. "
    "Вернуть это нельзя."
)
DELETE_YES = "🗑 Да, удалить"
DELETE_NO = "⬅️ Нет, оставить"
DELETED = "✅ Твои данные удалены. Вернуться: /start"
NOT_DELETED = "👌 Ничего не удаляю."
IN_PRIVATE = "🔒 Это лучше в личке."
OPEN_PRIVATE = "💬 Открыть личку"
UNKNOWN = "🤷 Не понял.\n\n➕ Новая игра: /creategame\n📅 Твои игры: /activegames"
GAMES_TITLE = "📅 Твои игры"
GAMES_EMPTY = "🤷 Ближайших игр нет. Собрать новую: /creategame"
COMMANDS_PRIVATE = {
    "creategame": "➕ Собрать игру",
    "activegames": "📅 Мои игры",
    "reminders": "🔔 Включить или выключить напоминания",
    "privacy": "🔒 Какие данные я храню",
    "delete_me": "🗑 Удалить мои данные",
}
COMMANDS_GROUP = {
    "creategame": "➕ Собрать игру",
    "activegames": "📅 Мои игры",
}
GAME_IN_GROUP = "⚽ Пара вопросов в личке, и карточка появится здесь."
GAME_IN_GROUP_BUTTON = "➕ Создать игру"
GAME_ANONYMOUS = "🙈 Напиши /creategame от своего имени, а не от имени чата или канала."
GAME_CHOOSE_CHAT = "💬 В каком чате играем? Кнопка внизу покажет чаты, где есть бот."
CHOOSE_CHAT_BUTTON = "💬 Выбрать чат"
CHOICE_CLOSED = "👌 Вернулись."
CHAT_CHOSEN = "💬 Собираем игру в чате «{chat}»."

# Создание и изменение игры

ASK_FIELD = "🏟 Поле уже есть?"
FIELD_YES = "✅ Да, есть"
FIELD_NO = "🔎 Ещё ищем"
ASK_MIN = "👥 Минимум людей? Напиши число."
ASK_MAX = "👥 Максимум людей? Напиши число."
DOES_NOT_MATTER = "🤷 Не важно"
ASK_DAY = "🗓 В какой день? Выбери или напиши: «{example}», «суббота»."
ASK_START = "🕖 Во сколько начало? Выбери или напиши: 19:30."
ASK_WINDOW = (
    "🕖 Когда удобно? Выбери или напиши: 19:00-22:00. Точное время решит тот, кто забронирует поле."
)
ASK_END = "🏁 До скольки играете? Например, 21:00."
ASK_PLACE = "📍 Где играем? Название поля или адрес."
ASK_MAP_POINT = "🗺 Где это на карте? Пришли ссылку из карт, адрес с номером дома или геопозицию 📎"
ASK_DISTRICT = "📍 В каком районе ищем поле?"
ASK_FIELD_PRICE = "💰 Сколько тенге стоит всё поле? Например, 15000."
ASK_APPROX_PRICE = "💰 Сколько тенге примерно с человека? Например, 2000."
ASK_RULES = "📋 Что важно знать игрокам? Обувь, манишки, длина таймов."
SKIP = "⏭ Пропустить"
REMOVE_VALUE = "🗑 Убрать"
KEEP_ANSWER = "➡️ Оставить"
BACK = "⬅️ Назад"
OTHER_DAY = "🗓 Другой день"


def current_answer(answer: str) -> str:
    """Строка под вопросом, на который уже отвечали."""
    line = " ".join(answer.split())
    return f"Сейчас: <b>{text(line if len(line) <= 100 else line[:99] + '…')}</b>"


# Следом бот повторяет вопрос с примером, поэтому здесь только то, что не так
BAD_PLAYERS = f"🤔 Нужно целое число от 1 до {config.MAX_PLAYERS_LIMIT}."
BAD_DAY = "🤔 Не понял день."
DAY_IN_PAST = "⌛ Этот день уже прошёл."
DAY_TOO_FAR = "🔭 Слишком далеко. Самый поздний день сейчас: {last}."
WRONG_WEEKDAY = "🤔 Дата и день недели не сходятся: получается «{day}»."
BAD_TIME = "🤔 Не понял время."
BAD_WINDOW = "🤔 Не понял промежуток."
BAD_PRICE = "🤔 Не понял сумму, нужно только число."
BAD_FIELD = "👇 Ответь кнопкой."
BAD_MAP_POINT = "🤔 По этому карту не открыть."
MIN_ABOVE_MAX = "🤔 Минимум не может быть больше максимума."
OLD_QUESTION = "⌛ Этот вопрос уже не актуален."

PREVIEW = "👀 Так карточку увидят в чате. Публикуем?"
PREVIEW_CHANGED = "👀 Так будет после изменений. Сохраняем?"
PUBLISH = "🚀 Опубликовать"
ADD_DETAILS = "➕ Детали"
CHANGE = "✏️ Изменить"
CANCEL = "✖️ Отмена"
SAVE = "💾 Сохранить"
CHOOSE_TERM = "✏️ Что меняем?"
CHOOSE_DETAIL = "➕ Что добавим?"
TERM_BUTTONS = {
    "has_field": "🏟 Поле",
    "min_players": "👥 Минимум",
    "max_players": "👥 Максимум",
    "day": "🗓 День",
    "start": "🕖 Время",
    "end": "🏁 До скольки",
    "place": "📍 Место",
    "map_point": "🗺 На карте",
    "field_price": "💰 Цена поля",
    "district": "📍 Район",
    "approx_price": "💰 С человека",
    "rules": "📋 Правила",
}
DRAFT_DROPPED = "👌 Не публикуем. Если передумаешь: /creategame"
CHANGES_DROPPED = "👌 Всё остаётся как было."
PUBLISHED = "✅ Карточка появится в чате «{chat}»."
CHANGES_SAVED = "💾 Сохранил. О важном напишу всем."


def too_long(limit: int) -> str:
    return f"✂️ Нужен текст не длиннее {limit} символов."


# Управление игрой

MANAGE = "⚙️ Управлять игрой"
MANAGE_TITLE = "⚙️ Игра {when}"
MANAGE_EDIT = "✏️ Изменить"
MANAGE_LINK = "🔗 Ссылка"
MANAGE_INVITE = "📣 Позвать другой чат"
MANAGE_SEARCH = "🔎 Пора искать поле"
MANAGE_CANCEL = "🚫 Отменить игру"
SEARCH_STARTED = "🔎 Ищем поле. Спрошу каждого, точно ли он идёт."
CANCEL_ASK_REASON = "🚫 Почему отменяем игру {when}? Причину увидят все."
CANCEL_WRITE_REASON = "Выбери или напиши свою."
CANCEL_REASONS = {
    "weather": "🌧 Погода",
    "people": "👥 Мало людей",
    "field": "🏟 Нет поля",
}
CANCEL_NO_REASON = "Без причины"  # со значком рядом с другой кнопкой не помещается
CANCEL_QUESTION = "🚫 Отменить игру {when}? Напишу всем, кто записался."
CANCEL_REASON = "💬 Причина: {reason}"
CANCEL_YES = "🚫 Да, отменить"
MANAGE_FINISH = "🏁 Закончили"
FINISHED_BY_AUTHOR = "🏁 Игра закрыта."
CANCELLED_BY_AUTHOR = "🚫 Игра отменена. Напишу всем."
GAME_LINK = "🔗 По этой ссылке можно записаться и без общего чата:\n{link}"

# Приглашения

INVITE_CHOOSE = "📣 Какой чат позвать на игру {when}? Кнопка внизу покажет чаты, где есть бот."
INVITE_PUBLISHED = "✅ Карточка появится в чате «{chat}». Состав общий."
INVITE_ASKED = "⏳ Спросил автора. Если согласится, карточка появится в чате «{chat}»."
INVITE_REQUEST = "👋 {inviter} зовёт на твою игру {when} чат «{chat}». Разрешить?"
INVITE_APPROVE = "✅ Разрешить"
INVITE_REJECT = "❌ Отклонить"
INVITE_APPROVED = "✅ Карточка появится в чате «{chat}»."
INVITE_REJECTED = "👌 Чат «{chat}» не позвали."

# Бронь поля

BOOKING_START = "🏟 Бронь за тобой до {until}. Когда забронируешь, напиши название поля или адрес."
BOOKING_CONFIRMED = "✅ Точно идут"
BOOKING_UNANSWERED = "🤔 Ждём ответа"
BOOKING_WISHES = "🕖 Хотели: {window}"
BOOKING_ASK_START = "🕖 Во сколько начало? Например, 19:30. Хотели: {window}."
BOOKING_READY = "👀 Проверь и сохрани, после этого напишу всем."
BOOKING_SAVE = "💾 Сохранить"
BOOKING_ADD_END = "🏁 До скольки"
BOOKING_ADD_MAP_POINT = "🗺 Точка на карте"
BOOKING_SAVED = "🏟 Поле записал, напишу всем. Если бронь сорвётся, жми кнопку ниже."
BOOKING_GIVEN_UP = "👌 Бронь снята."
OBJECTED = "👌 Понял, тебя не ждём."

# Карточка

STATUS_TITLES = {
    GameStatus.RECRUITING: "⚽ <b>Набираем состав</b>",
    GameStatus.GATHERING: "⚽ <b>Собираем людей, ищем поле</b>",
    GameStatus.FIELD_SEARCH: "🔎 <b>Люди есть, ищем поле</b>",
    GameStatus.CONFIRMED: "🎉 <b>Игра собралась</b>",
    GameStatus.FINISHED: "🏁 <b>Игра прошла</b>",
    GameStatus.CANCELLED: "🚫 <b>Игра отменена</b>",
}
CARD_DEMO = "демо"
CARD_FULL = "🔒 <b>ЗАПОЛНЕНО</b>"
CARD_WHEN = "🗓"
CARD_UNTIL = "🏁 До"
CARD_UNTIL_ANY = "как пойдёт"
CARD_PLACE = "📍"
CARD_DISTRICT = "📍 Район:"
CARD_PRICE = "💰"
CARD_RULES = "📋"
CARD_GOING = "Идут"
CARD_QUEUE = "⏳ <b>Лист ожидания</b>"
CARD_DECLINED = "❌ <b>Отказались</b>"
CARD_LATE = "🏃 подойдёт позже"
CARD_UNANSWERED = "🤔 ждём ответа"
CARD_BUTTON_JOIN = "✅ Иду"
CARD_BUTTON_QUEUE = "⏳ В лист ожидания"
CARD_BUTTON_DECLINE = "❌ Не смогу"
CARD_BUTTON_ADD_GUEST = "➕ Гость"
CARD_BUTTON_REMOVE_GUEST = "➖ Гость"
CARD_BUTTON_BOOK = "🏟 Бронирую я"
CARD_BUTTON_GIVE_UP = "↩️ Отказаться от брони"
CARD_BOOKING = "⏳ Поле бронирует {name}, ждём до {until}"
CARD_BUTTON_MAP = "🗺 Открыть на карте"
CARD_BUTTON_INVITE = "📣 Позвать другой чат"
CARD_EMPTY = "Пока никто не записался"
CARD_NOBODY = "Никто не записался"


def game_button(when: datetime, place: str | None) -> str:
    """Подпись кнопки в списке игр."""
    return f"⚽ {moment(when)}" + ("" if place is None else f", {place[:30]}")


def share_now(value: int) -> str:
    return f"сейчас {share(value)}"


def share(value: int) -> str:
    return f"по {money(value)} с человека"


def approx_price(value: int) -> str:
    return f"примерно {money(value)} с человека"


def squad_size(people: int) -> str:
    """Состав игры, которая прошла или отменена."""
    return f"В составе {count(people, 'человек', 'человека', 'человек')}" if people else CARD_NOBODY


def people_line(people: int, minimum: int | None, maximum: int | None) -> str:
    """«Идут: 8 из 12, минимум 10». Что не имеет значения, не показывается."""
    if maximum is not None:
        line = f"{CARD_GOING}: {people} из {maximum}"
    elif people:
        line = f"{CARD_GOING}: {people}"
    else:
        line = CARD_EMPTY
    return line if minimum is None else f"{line}, минимум {minimum}"


def previous_limits(changed: dict[str, int | None]) -> str:
    """Прежние минимум и максимум, если их меняли."""
    parts = [
        f"{label} {value if value is not None else 'не важен'}"
        for name_, label in (("min_players", "минимум"), ("max_players", "максимум"))
        if name_ in changed
        for value in [changed[name_]]
    ]
    return f"было: {', '.join(parts)}"


def and_more(number: int) -> str:
    return f"и ещё {number}"


# Ответы на нажатия


def reply(result: Reply) -> str:
    going = (
        f"{result.people} из {result.max_players}"
        if result.max_players is not None
        else count(result.people, "человек", "человека", "человек")
    )
    guests = count(result.guests, "гость", "гостя", "гостей") if result.guests else "никого"
    match result.outcome:
        case Outcome.JOINED:
            return f"✅ Ты в составе! Сейчас {going}."
        case Outcome.ALREADY_IN:
            return "✅ Ты уже в составе."
        case Outcome.QUEUED:
            return f"⏳ Ты в листе ожидания, номер {result.position}. Освободится место, напишу."
        case Outcome.ALREADY_QUEUED:
            return f"⏳ Ты уже в листе ожидания, номер {result.position}."
        case Outcome.GUEST_ADDED:
            return f"➕ С тобой {guests}."
        case Outcome.GUEST_REMOVED:
            return f"➖ С тобой {guests}."
        case Outcome.DECLINED:
            return "👌 Понял, тебя не ждём. Если передумаешь, жми «Иду»."
        case Outcome.ALREADY_DECLINED:
            return "👌 Уже отмечено, что тебя не будет."
        case Outcome.CONFIRMED:
            return "🙌 Отлично, ждём тебя!"


REFUSALS = {
    Reason.GAME_NOT_FOUND: "🤷 Такой игры нет. Проверь ссылку.",
    Reason.GAME_CANCELLED: "🚫 Эту игру отменили.",
    Reason.GAME_FINISHED: "🏁 Эта игра уже прошла.",
    Reason.GAME_CHANGED: "📝 Условия изменились. Посмотри карточку и нажми кнопку под ней.",
    Reason.NO_ACCESS: "🔒 Эта игра не из твоих чатов. Попроси ссылку у автора.",
    Reason.NOT_AUTHOR: "🔒 Это может только автор игры.",
    Reason.NOT_IN_SQUAD: "🤷 Тебя нет в составе. Сначала нажми «Иду» на карточке.",
    Reason.FULL: "🔒 Заполнено. Можно встать в лист ожидания.",
    Reason.NO_GUESTS: "🤷 С тобой никого нет.",
    Reason.QUEUE_WITHOUT_GUESTS: "⏳ Гостей можно добавить, когда попадёшь в состав.",
    Reason.CHAT_NOT_FOUND: "🤷 Не нашёл этот чат. Добавь туда бота и напиши /creategame.",
    Reason.MIN_ABOVE_MAX: MIN_ABOVE_MAX,
    Reason.START_IN_PAST: "⌛ Это время уже прошло. Выбери другое.",
    Reason.WINDOW_TOO_SOON: (
        f"⌛ До начала меньше {config.GATHERING_MIN_LEAD.seconds // 3600} часов, "
        "поле найти не успеть. Выбери другое время."
    ),
    Reason.MAX_BELOW_SQUAD: "👥 Записалось уже больше людей. Выбери максимум побольше.",
    Reason.NOTHING_CHANGED: "🤷 Ничего не изменилось.",
    Reason.INVITE_EXISTS: "👌 Этот чат уже участвует в игре.",
    Reason.INVITE_PENDING: "⏳ Этот чат уже позвали, ждём ответа автора.",
    Reason.INVITE_REJECTED: "❌ Автор уже отказал этому чату.",
    Reason.TOO_MANY_CHATS: f"✋ На игру можно позвать не больше {config.MAX_CHATS_PER_GAME} чатов.",
    Reason.INVITE_ANSWERED: "👌 Ответ на это приглашение уже есть.",
    Reason.NOT_GATHERING: "🔎 Поле уже ищем.",
    Reason.MINIMUM_DECIDES: "👥 Поле начнём искать, как только наберётся минимум.",
    Reason.NOBODY_SIGNED_UP: "🤷 Пока никто не записался.",
    Reason.NOT_ENOUGH_PEOPLE: (
        "👥 Людей стало меньше минимума. Бронь не записал, снова собираем состав."
    ),
    Reason.NOT_SEARCHING: "👌 Поле сейчас искать не нужно.",
    Reason.BOOKING_TAKEN: "⏳ Поле уже бронирует другой игрок. Если не успеет, кнопка вернётся.",
    Reason.BOOKING_EXPIRED: "⌛ Время брони вышло. Нажми «Бронирую я» на карточке ещё раз.",
    Reason.NOT_BOOKER: "🔒 Поле бронирует другой человек.",
    Reason.GAME_STARTED: "⚽ Игра уже началась.",
    Reason.GAME_NOT_STARTED: "⏳ Игра ещё не началась.",
}


def alert(place: str) -> str:
    """Сообщение владельцу о сбое."""
    return f"⚠️ Сбой в боте: {escape(place, quote=False)}. Подробности в журнале."


FAILURE = "🛠 Что-то сломалось, ошибку записал. Попробуй чуть позже."

# Уведомления

GATHERED = "🎉 Игра собралась!\n🗓 {when}\n✅ {people}"
CHANGED = "📝 Игра изменилась"
CONFIRM_CHANGE = "📝 Игра изменилась. Тебе подходит? Ответь до {deadline}, иначе место освободится."
CONFIRM_LAST_CALL = "⏳ Идёшь на игру {when}? Ответь до {deadline}, иначе место отдадим другим."
PROMOTED = "🎉 Место освободилось, ты в составе!\n🗓 {when}"
SEAT_LOST = (
    "⌛ Ответа не было, и место на игру {when} освободилось. Идёшь? Нажми «Иду» на карточке."
)
CANCELLED = "🚫 Игра {when} отменена."
FIELD_FOUND = "🏟 Поле найдено, играем!\n🗓 {when}"
FIELD_LOST = "🔎 Бронь сорвалась, снова ищем поле. Состав прежний."
FIELD_LOST_SHORT = "🔎 Бронь сорвалась. Сначала соберём людей, потом найдём поле."
CONFIRM_SQUAD = "⚽ Людей хватает, ищем поле на {when}. Точно идёшь?"
CONFIRM_SQUAD_YES = "✅ Да"
BOOKING_OBJECTION = "🏟 Поле нашли, но не совсем как хотели:"
BOOKING_DEARER = "💰 {share} с человека, а думали {approx}"
BOOKING_OTHER_TIME = "🕖 {when}, а хотели {window}"
BOOKING_STAY = "👌 Если всё в порядке, ничего не нажимай."
BOOKING_OBJECT = "❌ Не подходит"
DEADLINE = "⏳ Поле на {when} так и не нашли. Перенести или отменить? Через час игра отменится."
DEADLINE_OTHER_DAY = "🗓 Другой день"
REMINDER = "⏰ Игра {when}. Будешь?"
SHORTAGE_INVITE = "🔎 На игру {when} набралось {people} из {minimum}. Позвать другой чат?"
SHORTAGE_NOTICE = (
    "🔎 Скоро игра {when}, а набралось {people} из {minimum}. Она состоится, если не отменишь."
)
SHORTAGE_INVITE_BUTTON = "📣 Позвать ещё"
REMINDERS_MUTE = "🔕 Не напоминать"
REMINDERS_OFF = "🔕 Напоминания выключены. Включить: /reminders"
REMINDERS_ON = "🔔 Напоминания включены: за день и за два часа до игры."
CONFIRM_YES = "✅ Буду"
CONFIRM_NO = "❌ Не смогу"
NOT_SET = "не указано"
CHANGE_LABELS = {
    "window_start": "🕖 С",
    "window_end": "🕖 До",
    "starts_at": CARD_WHEN,
    "ends_at": CARD_UNTIL,
    "place": CARD_PLACE,
    "district": CARD_DISTRICT,
    "field_price": "💰 Поле:",
    "approx_price": "💰 С человека:",
}
