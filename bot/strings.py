"""All user-facing text, in Russian. Edit wording here, not in handlers."""

APP_NAME = "Косатка"

# --- Onboarding ---

WELCOME = (
    f"Привет! Это {APP_NAME}, бот знакомств в Санкт-Петербурге, "
    "где первой пишет девушка.\n\n"
    "Давайте создадим анкету, это займёт пару минут. "
    "Отменить можно в любой момент командой /cancel."
)

ASK_ADULT = "Вам уже есть 18 лет?"
BTN_ADULT_YES = "Да, мне есть 18"
BTN_ADULT_NO = "Нет"
UNDERAGE = "Сервис доступен только с 18 лет. Мы не сохранили никаких ваших данных."

ASK_CONSENT = (
    "Чтобы показывать вашу анкету другим, мы сохраним:\n"
    "• ваш Telegram ID и имя\n"
    "• возраст, пол и с кем вы хотите познакомиться\n"
    "• город\n"
    "• текст о себе\n"
    "• ваши фотографии\n"
    "• ваши лайки, пары, жалобы и блокировки\n"
    "• ваши сообщения в чатах, чтобы показывать переписку. Текст хранится "
    "до 30 дней и удаляется раньше, если пара закрыта или вы удалили аккаунт\n"
    "• ваши действия в боте, для статистики\n\n"
    "Анкету увидят другие пользователи бота. "
    "Ваш юзернейм и номер телефона мы никому не показываем. "
    "Удалить все данные можно в любой момент командой /delete_me. "
    "После удаления остаётся только обезличенная статистика, "
    "по которой вас нельзя узнать.\n\n"
    "Вы согласны на хранение и обработку этих данных?"
)
BTN_CONSENT_YES = "Да, даю согласие"
BTN_CONSENT_NO = "Нет"
CONSENT_DECLINED = (
    "Без согласия мы не можем создать анкету. Мы ничего не сохранили. "
    "Если передумаете, отправьте /start."
)

ASK_GENDER = "Кто вы?"
BTN_GENDER_FEMALE = "Женщина"
BTN_GENDER_MALE = "Мужчина"

ASK_PREFERENCE = "С кем хотите познакомиться?"
BTN_PREF_WOMEN = "С женщинами"
BTN_PREF_MEN = "С мужчинами"
BTN_PREF_EVERYONE = "Со всеми"

ASK_AGE = "Сколько вам лет? Напишите число."
AGE_INVALID = "Напишите возраст числом, например 27."

ASK_AGE_RANGE = (
    "Какой возраст вам интересен? "
    "Напишите диапазон, например 25-35. Минимум 18."
)
AGE_RANGE_INVALID = "Напишите два числа от 18 до 99, например 25-35."

ASK_CITY = "В каком вы городе?"
BTN_CITY_SPB = "Санкт-Петербург"
BTN_CITY_OTHER = "Другой город"
CITY_NOT_SUPPORTED = (
    "Пока мы работаем только в Санкт-Петербурге. Мы ничего не сохранили. "
    "Возвращайтесь позже!"
)

ASK_BIO = "Расскажите немного о себе (до 500 символов)."
BIO_INVALID = "Напишите о себе текстом, не длиннее 500 символов."

ASK_PHOTOS = "Отправьте от 1 до 3 фотографий. Пожалуйста, только свои фото."
PHOTO_ADDED = "Фото {count} из {max} добавлено. Отправьте ещё или нажмите «Готово»."
BTN_PHOTOS_DONE = "Готово"
PHOTO_NEEDED = "Нужна хотя бы одна фотография."
PHOTO_EXPECTED = "Пожалуйста, отправьте фотографию (как фото, а не как файл)."

PROFILE_SAVED = "Анкета готова! Вот как её увидят другие:"

CANCELLED = (
    "Создание анкеты отменено. Мы ничего не сохранили. "
    "Чтобы начать заново, отправьте /start."
)
NOTHING_TO_CANCEL = "Сейчас нечего отменять."
USE_BUTTONS = "Пожалуйста, выберите вариант кнопкой выше."

# --- Profile ---

ALREADY_REGISTERED = "У вас уже есть анкета:"
NO_PROFILE = "У вас пока нет анкеты. Отправьте /start, чтобы создать её."
PROFILE_CARD = "{name}, {age}\n{city}\n\n{bio}"

BTN_REDO = "Заполнить заново"
REDO_START = (
    "Заполним анкету заново. Пока вы не закончите, другие видят прежнюю. "
    "Отменить можно командой /cancel."
)
REDO_CANCELLED = "Изменения отменены. Ваша прежняя анкета осталась без изменений."
CITY_NOT_SUPPORTED_REDO = (
    "Пока мы работаем только в Санкт-Петербурге. "
    "Ваша прежняя анкета осталась без изменений."
)

# --- Browsing ---

BROWSE_HINT = "Отправьте /browse, чтобы смотреть анкеты."
BTN_LIKE = "❤️ Нравится"
BTN_PASS = "Пропустить"
NO_MORE_PROFILES = "Пока анкеты закончились. Загляните позже: /browse."
PHOTO_ADDED_IN_APP = "📷 Это фото добавлено в вашу анкету."
NO_PHOTO = "Фото для тестовой анкеты не добавлено."

# --- Matches ---

MATCH_YOU_WRITE_FIRST = (
    "Это взаимно! 🎉 У вас пара: {name}.\n\n"
    "У вас есть 24 часа, чтобы написать первой. Если вы не напишете, пара исчезнет."
)
MATCH_SHE_WRITES_FIRST = (
    "Это взаимно! 🎉 У вас пара: {name}.\n\n"
    "У неё есть 24 часа, чтобы написать первой. Мы сообщим, когда она напишет."
)
MATCH_EITHER_WRITES = (
    "Это взаимно! 🎉 У вас пара: {name}.\n\n"
    "У вас есть 24 часа, чтобы начать разговор. Начать может любой из вас, "
    "но только один."
)
BTN_WRITE = "✍️ Написать"

# --- Chat ---

ASK_FIRST_MESSAGE = "Напишите первое сообщение для {name}. Выйти: /stop."
CHAT_OPENED = (
    "Чат с {name}. Всё, что вы напишете, получит {name}. "
    "Выйти из чата: /stop."
)
FIRST_MESSAGE_SENT = "Сообщение отправлено! Ответ придёт сюда же."
FIRST_MESSAGE_RECEIVED = "💬 {name} пишет вам:\n\n{text}"
RELAYED_MESSAGE = "💬 {name}:\n{text}"
MESSAGE_TOO_LONG = "Слишком длинное сообщение. Уложитесь в 1000 символов."
TEXT_ONLY = "Пока можно отправлять только текст."
NOT_DELIVERED = "Не удалось доставить сообщение. Возможно, собеседник остановил бота."
CHAT_LEFT = "Вы вышли из чата. Вернуться можно через /matches."
BTN_REPLY = "↩️ Ответить"
BTN_OPEN_CHAT = "💬 Открыть чат"
# Sent by the bot when someone writes in the Mini App. The text itself stays in the app.
PING_NEW_MESSAGE = "💬 Новое сообщение от {name}."
PING_FIRST_MESSAGE = "💬 {name} начинает разговор с вами!"
BTN_OPEN_APP_CHAT = "Открыть чат"

CANNOT_WRITE_NOT_ALLOWED = "В этой паре первой пишет девушка. Мы сообщим, когда она напишет."
CANNOT_WRITE_TOO_LATE = "24 часа уже прошли, эта пара больше не активна."
CANNOT_WRITE_ALREADY_STARTED = "В этой паре разговор уже начат."
CANNOT_WRITE_UNAVAILABLE = "Этот разговор больше недоступен."

# Sent once to whoever may write first, when a few hours of the 24 are left.
EXPIRY_REMINDER = "⏳ Осталось {hours} ч., чтобы написать {name}. Потом пара исчезнет."
EXPIRED_STARTER = "24 часа прошли, и пара с {name} распалась."
EXPIRED_WAITER = (
    "{name} не написала в течение 24 часов, и пара распалась. "
    "Продолжайте смотреть анкеты: /browse."
)
EXPIRED_EITHER = "Никто из вас не написал за 24 часа, и пара с {name} распалась."

NO_MATCHES = "Пока у вас нет пар. Смотрите анкеты: /browse."
MATCHES_HEADER = "Ваши пары:"
MATCH_LINE_YOUR_TURN = "{name}: ваша очередь написать. Осталось {hours} ч."
MATCH_LINE_WAITING = "{name}: ждём её первого сообщения. Осталось {hours} ч."
MATCH_LINE_ACTIVE = "{name}: разговор начат."

# --- Report and block ---

BTN_REPORT = "⚠️ Пожаловаться"
BTN_BLOCK = "🚫 Заблокировать"

ASK_REPORT_REASON = "Что случилось? Мы проверим каждую жалобу."
REPORT_REASON_LABELS = {
    "fake": "Фейк или спам",
    "rude": "Оскорбления",
    "explicit": "Непристойные фото или сообщения",
    "minor": "Похоже, младше 18",
    "other": "Другое",
}
REPORT_SENT = (
    "Спасибо, жалоба отправлена. Этот человек больше не увидит вас "
    "и не сможет вам писать. Смотреть анкеты дальше: /browse."
)

ASK_BLOCK_CONFIRM = "Заблокировать {name}? Вы больше не увидите друг друга, переписка закончится."
BTN_BLOCK_YES = "Да, заблокировать"
BTN_BLOCK_NO = "Отмена"
BLOCKED = "{name} заблокирован(а). Смотреть анкеты дальше: /browse."
BLOCK_CANCELLED = "Хорошо, ничего не меняем."

# --- Delete account ---

ASK_DELETE_CONFIRM = (
    "Удалить аккаунт? Мы безвозвратно удалим анкету, фотографии, лайки, пары, "
    "жалобы и блокировки. Пары и переписки исчезнут и у ваших собеседников."
)
BTN_DELETE_YES = "Да, удалить всё"
BTN_DELETE_NO = "Отмена"
DELETED = (
    "Все ваши данные удалены. Спасибо, что попробовали Косатку! "
    "Если захотите вернуться, отправьте /start."
)
DELETE_CANCELLED = "Хорошо, ничего не удаляем."

# --- Bans and admin ---

BANNED = "Ваш аккаунт заблокирован за нарушение правил. Удалить свои данные можно командой /delete_me."
ADMIN_REPORT = (
    "⚠️ Жалоба\n"
    "От: {reporter_name} (id {reporter_id})\n"
    "На: {reported_name} (id {reported_id})\n"
    "Причина: {reason}\n"
    "Всего жалоб на этого человека: {total}"
)
BTN_BAN = "🔨 Забанить"
ADMIN_BANNED = "Пользователь {user_id} забанен."
ADMIN_ALREADY_BANNED = "Пользователь {user_id} уже забанен."
ADMIN_UNBANNED = "Пользователь {user_id} разбанен."
ADMIN_NOT_BANNED = "Пользователь {user_id} не был забанен."
# Moderation queue in the Mini App.
REJECT_REASON_LABELS = {
    "photo": "Фото не подходят: нужны ваши собственные фото, где видно лицо",
    "bio": "Текст анкеты нарушает правила",
    "fake": "Анкета похожа на фейк",
    "other": "Анкета не соответствует правилам",
}
PROFILE_REJECTED = (
    "Ваша анкета не прошла проверку и пока не показывается другим.\n"
    "Причина: {reason}.\n\n"
    "Исправьте анкету во вкладке «Профиль» в приложении или через /profile, "
    "и мы посмотрим её снова."
)
ADMIN_USAGE = "Использование: /ban <id> [причина] или /unban <id>"

# --- Command menu (shown by Telegram next to the input field) ---

COMMANDS = {
    "browse": "Смотреть анкеты",
    "matches": "Мои пары и чаты",
    "profile": "Моя анкета",
    "stop": "Выйти из чата",
    "delete_me": "Удалить аккаунт и все данные",
}

# --- Mini App ---

# Text of the button next to the message field that opens the Mini App.
WEBAPP_MENU_BUTTON = APP_NAME
# Everything the Mini App page shows. The page loads this from /api/strings.
# {name} is replaced by the page.
WEBAPP = {
    "like": BTN_LIKE,
    "pass": BTN_PASS,
    "report": BTN_REPORT,
    "block": BTN_BLOCK,
    "cancel": "Отмена",
    "ok": "Хорошо",
    "report_title": ASK_REPORT_REASON,
    "report_reasons": REPORT_REASON_LABELS,
    "report_sent": "Спасибо, жалоба отправлена. Этот человек больше не увидит вас.",
    "block_confirm": "Заблокировать {name}? Вы больше не увидите друг друга.",
    "blocked": "{name} заблокирован(а).",
    "match_title": "Это взаимно!",
    "match": "{name} тоже ставит вам лайк. Подробности мы написали в чат с ботом.",
    "match_to_chat": "Перейти в чат",
    "match_keep_browsing": "Смотреть дальше",
    "no_more_title": "Вы посмотрели все анкеты",
    "no_more": (
        "Новые люди появляются каждый день, загляните завтра. "
        "Чем больше людей, тем больше пар: позовите друзей."
    ),
    "no_photo": NO_PHOTO,
    "invite": "Позвать друзей",
    "check_again": "Проверить ещё раз",
    # The message friends receive with the bot link, when shared from the app.
    "invite_text": (
        f"Попробуй {APP_NAME}: бот знакомств в Петербурге, где первой пишет девушка."
    ),
    "no_profile_title": "Сначала создайте анкету",
    "no_profile": "Это займёт пару минут. Вернитесь в чат с ботом и отправьте /start.",
    "create_profile": "Перейти в чат",
    "open_in_telegram": "Откройте приложение через кнопку в чате с ботом в Telegram.",
    "banned": BANNED,
    "error": "Что-то пошло не так. Закройте приложение и откройте его ещё раз.",
    # Matches screen. {hours} is replaced by the page.
    "tab_browse": "Анкеты",
    "tab_matches": "Пары",
    "no_matches_title": "Пока нет пар",
    "no_matches": "Ставьте лайки. Когда симпатия взаимна, пара появится здесь.",
    "to_browse": "Смотреть анкеты",
    "match_your_turn": "Ваша очередь написать. Осталось {hours} ч.",
    "match_waiting": "Ждём её первого сообщения. Осталось {hours} ч.",
    "match_active": "Разговор начат",
    "write": BTN_WRITE,
    "open_chat": BTN_OPEN_CHAT,
    "more": "Ещё",
    "back": "Назад",
    "message_placeholder": "Сообщение",
    "send": "Отправить",
    "chat_start": "Начните разговор. Осталось {hours} ч.",
    "chat_no_messages": "Здесь пока нет сообщений.",
    "too_long": MESSAGE_TOO_LONG,
    # Профиль tab.
    "tab_profile": "Профиль",
    "photos_title": "Фото",
    "photo_main": "Главное",
    "photo_make_main": "Сделать главным",
    "photo_remove": "Удалить фото",
    "photo_add": "Добавить",
    "photo_uploading": "Загружаем фото…",
    "bio_title": "О себе",
    "age_title": "Ваш возраст",
    "preference_title": ASK_PREFERENCE,
    "preferences": {"women": BTN_PREF_WOMEN, "men": BTN_PREF_MEN, "everyone": BTN_PREF_EVERYONE},
    "age_range_title": "Кого показывать по возрасту",
    "age_from": "от",
    "age_to": "до",
    "save": "Сохранить",
    "saved": "Сохранено ✓",
    "profile_note": (
        "Имя и город берутся из анкеты. Чтобы сменить пол, заполните анкету "
        "заново: /profile в чате с ботом."
    ),
    # Модерация tab, only for admins.
    "tab_admin": "Модерация",
    "admin_profiles": "Новые и изменённые анкеты",
    "admin_reports": "Жалобы",
    "admin_empty_title": "Очередь пуста",
    "admin_empty": "Новых анкет и жалоб нет.",
    "approve": "Одобрить",
    "reject": "Отклонить",
    "reject_title": "Почему отклоняем?",
    "reject_reasons": REJECT_REASON_LABELS,
    "dismiss": "Отклонить жалобу",
    "ban": BTN_BAN,
    "ban_confirm": "Забанить {name}? Все его или её пары закроются.",
    "report_line": "{reporter} пожаловался(ась): {reason}",
    "gender_labels": {"female": "женщина", "male": "мужчина"},
    "preference_labels": {"women": "ищет женщин", "men": "ищет мужчин", "everyone": "ищет всех"},
    # Premium fake-door test: offers that log a tap and say "soon". Nothing is sold.
    "premium_extend": "⏳ +24 часа",
    "premium_who_liked": "💛 Вас уже лайкнули: {count}. Посмотреть, кто",
    "premium_soon_title": "Скоро в Косатке Premium",
    "premium_soon": (
        "Мы только готовим эту функцию. Спасибо, что заглянули: "
        "так мы понимаем, что сделать первым."
    ),
    # Статистика view of the Модерация tab.
    "admin_view_queue": "Очередь",
    "admin_view_stats": "Статистика",
    "stats_headlines": {
        "profiles": "Анкет",
        "came_back_pct": "Вернулись хотя бы раз",
        "matches": "Пар всего",
        "first_message_pct": "Она написала первой",
        "reply_pct": "Получили ответ",
    },
    "stats_no_data": "Пока нет данных",
    "stats_note": "Те же запросы, что и python -m analytics.report. Названия столбцов как в SQL.",
    "profile_errors": {
        "bad_bio": BIO_INVALID,
        "bad_age": "Укажите возраст от 18 до 99.",
        "bad_age_range": "Укажите возраст от 18 до 99, и «от» не больше, чем «до».",
        "bad_preference": "Выберите, с кем хотите познакомиться.",
        "too_many_photos": "Можно загрузить не больше 3 фотографий.",
        "last_photo": PHOTO_NEEDED,
        "bad_photo": "Не получилось загрузить это фото. Попробуйте другое.",
    },
    "cannot_write": {
        "not_allowed": CANNOT_WRITE_NOT_ALLOWED,
        "too_late": CANNOT_WRITE_TOO_LATE,
        "unavailable": CANNOT_WRITE_UNAVAILABLE,
        "not_found": CANNOT_WRITE_UNAVAILABLE,
        "already_started": CANNOT_WRITE_ALREADY_STARTED,
    },
}
# /browse offers the Mini App when it is set up.
BROWSE_IN_APP = "Смотреть анкеты удобнее в приложении. Или продолжайте здесь, в чате."
BTN_OPEN_APP = "📱 Открыть приложение"
BTN_BROWSE_IN_CHAT = "Смотреть в чате"

# --- Fallbacks ---

STALE_BUTTON = "Эта кнопка больше не активна."
UNKNOWN = "Я понимаю команды /browse, /matches, /profile и /delete_me."
