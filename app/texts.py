"""Все тексты бота. Пользовательский текст перед вставкой в разметку экранируется."""

from datetime import date, datetime
from html import escape

from app import config
from app.domain.plural import count
from app.domain.schedule import to_local
from app.domain.status import GameStatus
from app.services.errors import Reason
from app.services.signups import Outcome, Reply
from app.services.stats import StatsLine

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
    near = {0: "Сегодня", 1: "Завтра"}.get((value - today).days)
    return day(value) if near is None else f"{near}, {short_day(value)}"


def clock_time(moment: datetime) -> str:
    return f"{to_local(moment):%H:%M}"


def moment(value: datetime) -> str:
    return f"{day(to_local(value).date())}, {clock_time(value)}"


def window(start: datetime, end: datetime) -> str:
    return f"{day(to_local(start).date())}, с {clock_time(start)} до {clock_time(end)}"


def money(value: int) -> str:
    return f"{value:,}".replace(",", " ") + " ₸"


# Команды

START = (
    "⚽ Привет! {name} собирает футбол сразу в нескольких чатах: одна игра, один состав, "
    "записаться можно одним нажатием.\n\n"
    "Добавь меня в свой чат и напиши там /game@{username}. "
    "Или создай игру прямо здесь: /game.\n\n"
    "Список /globalstats общий для всех чатов с ботом. Не хочешь в нём быть: "
    "открой его и нажми «Скрыть меня». Какие данные я храню: /privacy."
)
GREETING = (
    "⚽ Привет! Я собираю людей на футбол, в том числе из соседних чатов.\n\n"
    "Создать игру: /game@{username}. Записаться: одна кнопка под карточкой игры."
)
HELP = (
    "Что я умею:\n"
    "/game: собрать игру\n"
    "/games: мои ближайшие игры\n"
    "/stats: кто и как часто приходит\n"
    "/globalstats: то же по всем чатам\n"
    "/reminders: включить или выключить напоминания\n"
    "/privacy: какие данные я храню\n"
    "/delete_me: удалить мои данные\n\n"
    "В группе пиши команды с моим именем, например /game@{username}: так они точно дойдут."
)
PRIVACY = (
    "Что я храню: твой Telegram ID, имя, username, записи на игры и отметки о явке. "
    "Сообщения из чатов не сохраняю.\n\n"
    "Твоё имя видят люди из всех чатов, где есть карточка игры. "
    "В /stats чата попадают только те, кто записывался через этот чат. "
    "Список /globalstats общий для всех чатов с ботом, из него можно выйти: "
    "открой его и нажми «Скрыть меня».\n\n"
    "Удалить свои данные: /delete_me."
)
DELETE_QUESTION = (
    "Удалить твои данные? Имя, username и Telegram ID сотрутся, записи на ближайшие игры "
    "снимутся, а игры, которые собираешь ты, отменятся. Вернуть это нельзя."
)
DELETE_YES = "Да, удалить"
DELETE_NO = "Нет, оставить"
DELETED = "Готово, твои данные удалены. Вернуться можно в любой момент: /start."
NOT_DELETED = "Хорошо, ничего не удаляю."
IN_PRIVATE = "Это лучше в личке."
OPEN_PRIVATE = "Открыть личку"
UNKNOWN = "Не понял. Создать игру: /game, все команды: /help."
GAMES_TITLE = "⚽ Твои ближайшие игры. Нажми на игру, чтобы открыть карточку."
GAMES_EMPTY = "Ближайших игр нет. Собрать новую: /game."
COMMANDS_PRIVATE = {
    "game": "Собрать игру",
    "games": "Мои ближайшие игры",
    "stats": "Моя явка",
    "globalstats": "Явка по всем чатам",
    "reminders": "Включить или выключить напоминания",
    "privacy": "Какие данные я храню",
    "delete_me": "Удалить мои данные",
    "help": "Что умеет бот",
}
COMMANDS_GROUP = {
    "game": "Собрать игру",
    "games": "Мои ближайшие игры",
    "stats": "Кто как часто приходит",
    "globalstats": "Явка по всем чатам",
    "help": "Что умеет бот",
}
GAME_IN_GROUP = "Пара вопросов в личке, и карточка игры появится здесь."
GAME_IN_GROUP_BUTTON = "Создать игру"
GAME_ANONYMOUS = "Напиши /game от своего имени: от имени чата или канала игру создать нельзя."
GAME_CHOOSE_CHAT = "В каком чате собираем игру? Нажми кнопку внизу и выбери чат, где есть бот."
CHOOSE_CHAT_BUTTON = "Выбрать чат"
CHAT_CHOSEN = "Собираем игру в чате «{chat}»."

# Создание и изменение игры

ASK_FIELD = "⚽ Поле уже есть?"
FIELD_YES = "Да, есть"
FIELD_NO = "Нет, ещё ищем"
ASK_MIN = "Сколько людей нужно минимум? Выбери или напиши число."
ASK_MAX = "Сколько людей максимум? Выбери или напиши число."
DOES_NOT_MATTER = "Не имеет значения"
ASK_DAY = "В какой день играем? Выбери или напиши, например «{example}» или «суббота»."
ASK_START = "Во сколько начало? Выбери или напиши, например 19:30."
ASK_WINDOW = (
    "Когда удобно играть? Выбери промежуток или напиши свой, например 19:00-22:00. "
    "Точное время выберет тот, кто забронирует поле."
)
ASK_END = "До скольки играете? Напиши время, например 21:00."
ASK_PLACE = "Где играем? Напиши название поля или адрес."
ASK_MAP_POINT = (
    "Где это на карте? Пришли ссылку из 2ГИС, Google, Яндекс или Apple Карт, точный адрес "
    "с номером дома или геопозицию через скрепку. Под карточкой появится кнопка, "
    "которая откроет карту."
)
ASK_DISTRICT = "В каком районе ищем поле?"
ASK_FIELD_PRICE = "Сколько стоит всё поле? Напиши сумму в тенге, например 15000."
ASK_APPROX_PRICE = "Сколько примерно выйдет с человека? Напиши сумму в тенге, например 2000."
ASK_RULES = "Что важно знать игрокам? Например, про обувь, манишки или длину таймов."
REMOVE_VALUE = "Не указывать"
BACK = "Назад"
OTHER_DAY = "Другой день"

BAD_PLAYERS = f"Нужно целое число от 1 до {config.MAX_PLAYERS_LIMIT}."
BAD_DAY = "Не понял день. Напиши, например, «{example}», «суббота» или «завтра»."
DAY_IN_PAST = "Этот день уже прошёл. Напиши другой, например «{example}»."
DAY_TOO_FAR = "Это слишком далеко. Самый поздний день сейчас: {last}."
WRONG_WEEKDAY = "Дата и день недели не сходятся: получается «{day}». Какой день нужен?"
BAD_TIME = "Не понял время. Напиши, например, 19:30 или просто 19."
BAD_WINDOW = "Не понял промежуток. Напиши, например, 19:00-22:00."
BAD_PRICE = "Не понял сумму. Напиши только число, например 15000."
BAD_FIELD = "Ответь кнопкой: есть поле или ещё ищете."
BAD_MAP_POINT = (
    "По этому карту не открыть. Нужна ссылка на карту, адрес с номером дома, "
    "например «Абая 10», или геопозиция."
)
MIN_ABOVE_MAX = "Минимум не может быть больше максимума. Напиши другое число."
OLD_QUESTION = "Этот вопрос уже не актуален."

PREVIEW = "Так карточку увидят в чате. Публикуем?"
PREVIEW_CHANGED = "Так карточка будет выглядеть после изменений. Сохраняем?"
PUBLISH = "Опубликовать"
ADD_DETAILS = "Добавить детали"
CHANGE = "Изменить"
CANCEL = "Отмена"
SAVE = "Сохранить"
CHOOSE_TERM = "Что меняем?"
CHOOSE_DETAIL = "Что добавим?"
TERM_BUTTONS = {
    "has_field": "Поле есть или нет",
    "min_players": "Минимум людей",
    "max_players": "Максимум людей",
    "day": "День",
    "start": "Время",
    "end": "До скольки играем",
    "place": "Место",
    "map_point": "Точка на карте",
    "field_price": "Цена поля",
    "district": "Район",
    "approx_price": "Цена с человека",
    "rules": "Правила",
}
DRAFT_DROPPED = "Хорошо, не публикуем. Если передумаешь, напиши /game."
CHANGES_DROPPED = "Хорошо, всё остаётся как было."
PUBLISHED = "⚽ Готово, карточка появится в чате «{chat}». Управлять игрой можно здесь."
CHANGES_SAVED = "Сохранил. Карточки обновятся сами, а о важном напишу всем."


def too_long(limit: int) -> str:
    return f"Нужен текст не длиннее {limit} символов."


# Управление игрой

MANAGE = "Управлять игрой"
MANAGE_TITLE = "Игра {when}."
MANAGE_EDIT = "Изменить"
MANAGE_LINK = "Ссылка на игру"
MANAGE_INVITE = "Позвать другой чат"
MANAGE_SEARCH = "Пора искать поле"
MANAGE_CANCEL = "Отменить игру"
SEARCH_STARTED = "Ищем поле. Спрошу каждого, точно ли он идёт, а на карточке появится «Бронирую я»."
CANCEL_QUESTION = "Отменить игру {when}? Все записавшиеся получат сообщение."
CANCEL_YES = "Да, отменить"
CANCEL_NO = "Нет, играем"
MANAGE_FINISH = "Закончили"
FINISHED_BY_AUTHOR = "Игра закрыта. Сейчас спрошу, кто был."
CANCELLED_BY_AUTHOR = "Игра отменена. Всем сообщу."
GAME_LINK = "Ссылка на игру. По ней можно записаться, даже если человека нет в ваших чатах:\n{link}"

# Приглашения

NAMES_WARNING = "Люди из обоих чатов увидят имена друг друга."
INVITE_CHOOSE = (
    "Нажми кнопку внизу и выбери чат, который позвать на игру {when}. "
    "Бот должен быть в этом чате.\n\n" + NAMES_WARNING
)
INVITE_PUBLISHED = "Карточка появится в чате «{chat}». Состав общий."
INVITE_ASKED = "Спросил автора игры. Если он согласен, карточка появится в чате «{chat}»."
INVITE_REQUEST = (
    "👋 {inviter} зовёт на твою игру {when} чат «{chat}». Разрешить?\n\n" + NAMES_WARNING
)
INVITE_APPROVE = "Разрешить"
INVITE_REJECT = "Отклонить"
INVITE_APPROVED = "Карточка появится в чате «{chat}»."
INVITE_REJECTED = "Чат «{chat}» не позвали."

# Бронь поля

BOOKING_START = "🏟 Бронь за тобой до {until}. Как забронируешь поле, напиши его название или адрес."
BOOKING_CONFIRMED = "Точно идут"
BOOKING_UNANSWERED = "Не ответили"
BOOKING_WISHES = "Хотели играть: {window}"
BOOKING_ASK_START = "Во сколько начало? Напиши, например 19:30. Договаривались на {window}."
BOOKING_READY = "Проверь и сохрани, после этого всем придёт сообщение."
BOOKING_SAVE = "Сохранить"
BOOKING_ADD_END = "Указать, до скольки"
BOOKING_ADD_MAP_POINT = "Указать точку на карте"
BOOKING_SAVED = "🏟 Поле записал, всем сообщу. Если бронь сорвётся, нажми кнопку ниже."
BOOKING_GIVEN_UP = "Бронь снята."
OBJECTED = "Понял, тебя не ждём. На твою статистику это не повлияет."

# Карточка

STATUS_TITLES = {
    GameStatus.RECRUITING: "Набираем состав",
    GameStatus.GATHERING: "Собираем людей. Поле ищем",
    GameStatus.FIELD_SEARCH: "Люди есть, ищем поле",
    GameStatus.CONFIRMED: "Игра собралась",
    GameStatus.FINISHED: "Игра прошла",
    GameStatus.CANCELLED: "Игра отменена",
}
CARD_DEMO = "демо"
CARD_FULL = "ЗАПОЛНЕНО"
CARD_WHEN = "Когда"
CARD_UNTIL = "До скольки"
CARD_UNTIL_ANY = "как пойдёт"
CARD_PLACE = "Место"
CARD_DISTRICT = "Район"
CARD_PRICE = "Поле"
CARD_APPROX_PRICE = "С человека"
CARD_RULES = "Правила"
CARD_QUEUE = "Лист ожидания"
CARD_LATE = "подойдёт позже"
CARD_UNANSWERED = "не ответил"
CARD_BUTTON_JOIN = "Иду"
CARD_BUTTON_QUEUE = "В лист ожидания"
CARD_BUTTON_DECLINE = "Не смогу"
CARD_BUTTON_ADD_GUEST = "+1"
CARD_BUTTON_REMOVE_GUEST = "−1"
CARD_BUTTON_BOOK = "Бронирую я"
CARD_BUTTON_GIVE_UP = "Отказаться от брони"
CARD_BOOKING = "Поле бронирует {name}, ждём до {until}"
CARD_BUTTON_MAP = "Открыть на карте"
CARD_BUTTON_INVITE = "Позвать из другого чата"
CARD_EMPTY = "Пока никто не записался"
CARD_NOBODY = "Никто не записался"


def game_button(when: datetime, place: str | None) -> str:
    """Подпись кнопки в списке игр."""
    return moment(when) if place is None else f"{moment(when)}, {place[:30]}"


def share_now(value: int) -> str:
    return f"сейчас {share(value)}"


def share(value: int) -> str:
    return f"по {money(value)} с человека"


def approx_price(value: int) -> str:
    return f"примерно {money(value)}"


def squad_size(people: int) -> str:
    """Состав игры, которая прошла или отменена."""
    return f"В составе {count(people, 'человек', 'человека', 'человек')}" if people else CARD_NOBODY


def people_line(people: int, minimum: int | None, maximum: int | None) -> str:
    """«8 из 12, минимум 10». Что не имеет значения, не показывается."""
    if maximum is not None:
        line = f"{people} из {maximum}"
    elif people:
        line = count(people, "идёт", "идут", "идут")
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
    match result.outcome:
        case Outcome.JOINED:
            return f"Ты в составе! Сейчас {going}."
        case Outcome.ALREADY_IN:
            return "Ты уже в составе."
        case Outcome.QUEUED:
            return (
                f"Ты в листе ожидания, номер {result.position}. "
                "Как только освободится место, запишу тебя и напишу."
            )
        case Outcome.ALREADY_QUEUED:
            return f"Ты уже в листе ожидания, номер {result.position}."
        case Outcome.GUEST_ADDED:
            guests = count(result.guests, "гость", "гостя", "гостей")
            return f"Записал. С тобой {guests}."
        case Outcome.GUEST_REMOVED:
            if not result.guests:
                return "Убрал. Теперь ты один."
            return f"Убрал. С тобой {count(result.guests, 'гость', 'гостя', 'гостей')}."
        case Outcome.DECLINED:
            return "Понял, тебя не ждём. Если передумаешь, нажми «Иду»."
        case Outcome.ALREADY_DECLINED:
            return "Уже отметил, что тебя не будет."
        case Outcome.CONFIRMED:
            return "Отлично, ждём тебя!"


# Явка

ATTENDANCE = "📋 Кто был на игре {when}? Сними отметку с тех, кто не пришёл, и нажми «Готово»."
ATTENDANCE_DONE = "Готово"
ATTENDANCE_SAVED = "Спасибо, записал."
ATTENDANCE_CAME = "✓ {name}"
ATTENDANCE_MISSED = "✗ {name}"
STATS_CHAT = "📊 Явка в этом чате: на скольких играх были"
STATS_EVERYWHERE = "📊 Явка по всем чатам: на скольких играх были"
STATS_OWN = "📊 Твоя явка: {score}."
STATS_EMPTY = "Пока нет ни одной сыгранной игры."
STATS_VISIBILITY = "Скрыть меня / Показать меня"
STATS_HIDDEN = "Тебя больше нет в общем списке. Нажми ещё раз, чтобы вернуться."
STATS_VISIBLE = "Ты снова в общем списке."


def stats_line(line: StatsLine) -> str:
    return f"{name(line.name)}: {score(line)}"


def score(line: StatsLine) -> str:
    """«9 из 10 игр», «1 из 1 игры»."""
    return f"{line.came} из {count(line.total, 'игры', 'игр', 'игр')}"


REFUSALS = {
    Reason.GAME_NOT_FOUND: "Такой игры нет. Проверь ссылку.",
    Reason.GAME_CANCELLED: "Эту игру отменили.",
    Reason.GAME_FINISHED: "Эта игра уже прошла.",
    Reason.GAME_CHANGED: "Условия игры изменились. Посмотри карточку и нажми ещё раз.",
    Reason.NO_ACCESS: "Эта игра не из твоих чатов. Попроси ссылку у автора.",
    Reason.NOT_AUTHOR: "Это может только автор игры.",
    Reason.NOT_IN_SQUAD: "Тебя нет в составе. Сначала нажми «Иду» на карточке.",
    Reason.FULL: "Заполнено. Можно встать в лист ожидания кнопкой на карточке.",
    Reason.NO_GUESTS: "С тобой никого нет.",
    Reason.QUEUE_WITHOUT_GUESTS: "Гостей можно добавить, когда попадёшь в состав.",
    Reason.CHAT_NOT_FOUND: "Не нашёл этот чат. Проверь, что бот в нём, и напиши там /game.",
    Reason.MIN_ABOVE_MAX: "Минимум не может быть больше максимума.",
    Reason.START_IN_PAST: "Это время уже прошло. Выбери другое.",
    Reason.WINDOW_TOO_SOON: (
        f"До начала меньше {config.GATHERING_MIN_LEAD.seconds // 3600} часов: "
        "найти поле уже не успеть. Выбери другое время."
    ),
    Reason.MAX_BELOW_SQUAD: "Записалось уже больше людей. Выбери максимум побольше.",
    Reason.NOTHING_CHANGED: "Ничего не изменилось.",
    Reason.INVITE_EXISTS: "Этот чат уже участвует в игре.",
    Reason.INVITE_PENDING: "Этот чат уже позвали, ждём ответа автора.",
    Reason.INVITE_REJECTED: "Автор уже отказал этому чату.",
    Reason.TOO_MANY_CHATS: f"На игру можно позвать не больше {config.MAX_CHATS_PER_GAME} чатов.",
    Reason.INVITE_ANSWERED: "Ответ на это приглашение уже есть.",
    Reason.NOT_GATHERING: "Поле уже ищем.",
    Reason.MINIMUM_DECIDES: "Поле начнём искать сами, как только наберётся минимум.",
    Reason.NOBODY_SIGNED_UP: "Пока никто не записался.",
    Reason.NOT_ENOUGH_PEOPLE: (
        "Пока искали поле, людей стало меньше минимума. Бронь не записал, снова собираем состав."
    ),
    Reason.NOT_SEARCHING: "Поле сейчас искать не нужно.",
    Reason.BOOKING_TAKEN: "Поле уже бронирует другой игрок. Если не успеет, кнопка появится снова.",
    Reason.BOOKING_EXPIRED: "Время брони вышло. Нажми «Бронирую я» на карточке ещё раз.",
    Reason.NOT_BOOKER: "Поле бронирует другой человек.",
    Reason.GAME_STARTED: "Игра уже началась.",
    Reason.GAME_NOT_STARTED: "Игра ещё не началась.",
    Reason.ATTENDANCE_CLOSED: "Явка этой игры уже записана.",
}


def alert(place: str) -> str:
    """Сообщение владельцу о сбое."""
    return f"⚠️ Сбой в боте: {escape(place, quote=False)}. Подробности в журнале."


FAILURE = "Что-то сломалось, я уже записал ошибку. Попробуй ещё раз чуть позже."

# Уведомления

GATHERED = "🎉 Игра собралась! {when}. {people}."
CHANGED = "📝 Игра изменилась."
CONFIRM_CHANGE = (
    "📝 Игра изменилась, проверь, подходит ли тебе. Ответь до {deadline}, иначе место освободится."
)
CONFIRM_LAST_CALL = (
    "⏳ Ждём ответа до {deadline}: идёшь на игру {when}? Не ответишь, место отдадим другим."
)
PROMOTED = "🎉 Место освободилось, ты в составе! Игра {when}. Если не сможешь, нажми «Не смогу»."
SEAT_LOST = (
    "Ответа так и не было, поэтому место на игру {when} освободилось. "
    "Если всё-таки идёшь, нажми «Иду» на карточке."
)
CANCELLED = "Игра {when} отменена."
FIELD_FOUND = "🏟 Поле найдено, играем! {when}."
FIELD_LOST = "🔎 Бронь сорвалась, снова ищем поле. Состав сохраняется."
FIELD_LOST_SHORT = "🔎 Бронь сорвалась. Сначала соберём людей, потом найдём другое поле."
CONFIRM_SQUAD = "⚽ Людей хватает, ищем поле на {when}. Точно идёшь?"
CONFIRM_SQUAD_YES = "Да"
BOOKING_OBJECTION = "🏟 Поле нашли, но не совсем так, как хотели."
BOOKING_DEARER = "Выходит {share} с человека, а думали {approx}."
BOOKING_OTHER_TIME = "Начало {when}, а хотели {window}."
BOOKING_STAY = "Если всё в порядке, ничего нажимать не нужно."
BOOKING_OBJECT = "Не подходит"
DEADLINE = (
    "⏳ Поле на {when} так и не нашли. Перенести на другой день или отменить? "
    "Если не ответишь за час, игра отменится."
)
DEADLINE_OTHER_DAY = "Другой день"
REMINDER = "⏰ Напоминаю: игра {when}. Будешь?"
SHORTAGE_INVITE = (
    "🔎 На игру {when} пока набралось {people} из {minimum} нужных. Позвать другой чат?"
)
SHORTAGE_NOTICE = (
    "🔎 Скоро игра {when}, а набралось {people} из {minimum} нужных. "
    "Она всё равно состоится, если ты её не отменишь."
)
SHORTAGE_INVITE_BUTTON = "Позвать ещё"
REMINDERS_MUTE = "Не напоминать"
REMINDERS_OFF = "Напоминания выключены. Включить снова: /reminders."
REMINDERS_ON = "Напоминания включены: за день и за два часа до игры."
CONFIRM_YES = "Буду"
CONFIRM_NO = "Не смогу"
NOT_SET = "не указано"
CHANGE_LABELS = {
    "window_start": "Начало промежутка",
    "window_end": "Конец промежутка",
    "starts_at": "Начало",
    "ends_at": "До скольки",
    "place": "Место",
    "district": "Район",
    "field_price": "Поле целиком",
    "approx_price": "С человека",
}
