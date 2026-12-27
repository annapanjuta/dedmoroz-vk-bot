import random
import threading
import json
import os
import time
import requests
from datetime import datetime

import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from vk_api.utils import get_random_id
from vk_api.upload import VkUpload

# Бот сначала попробует взять токен из настроек хостинга (BotHost),
# и только если там пусто — возьмёт запасной (который ты вставишь ниже)
TOKEN = os.getenv("TOKEN") or "vk1.a.fwYAJCRsX1xIlN5P0vcQY8dDxgyEiSFltnmshyEBQBeljPQTw0SodmBdyPnAMYnjOXQ64psMZXIh8tF_a0uFklnXU1ELOzEhd65cNHln4sT_878Ly_YZc-xRxYViVKh4GpDNtOl2oaOU1VUbMaEOOFK0rX8PfXb2wgy2Iet-oQh1T4JA8Ei5HIze6ndcqDBljXrA4iBvyxrwcQPUm9CGgQ"
GROUP_ID = 244482839
# Ссылка на твою группу — обязательно вставь сюда свою!
GROUP_LINK = "https://vk.ru/po4ta_ng"  # <-- ЗАМЕНИ НА СВОЮ ССЫЛКУ

PAUSE_MINUTES = [1, 2, 3]
STATE_FILE = "bot_state.json"
# Сколько дней должно пройти, чтобы можно было писать новое письмо (примерно 7 месяцев)
RESET_DAYS = 210

vk_session = vk_api.VkApi(token=TOKEN)
vk = vk_session.get_api()
longpoll = VkBotLongPoll(vk_session, GROUP_ID)

# ===== СТИКЕРЫ =====
upload = VkUpload(vk_session)

STICKER_FILES = {
    "hello": "stickers/hi.png",
    "welcome": "stickers/rehi.png",
    "already": "stickers/stop.png",
    "run": "stickers/ran.png",
    "hush": "stickers/ts.png",
    "bye": "stickers/bye.png",
    "write": "stickers/write.png",
    "ng": "stickers/ng.png",
}

STICKER_ATTACHMENTS = {}

def upload_stickers():
    for key, path in STICKER_FILES.items():
        try:
            photos = upload.photo_messages(path)
            STICKER_ATTACHMENTS[key] = f"photo{photos[0]['owner_id']}_{photos[0]['id']}"
            print("СТИКЕР ЗАГРУЖЕН:", key, "->", STICKER_ATTACHMENTS[key])
        except Exception as e:
            print("ОШИБКА ЗАГРУЗКИ СТИКЕРА:", key, e)
            print("Проверь, что файл существует по пути:", path)

upload_stickers()
print("=== БЕЛЬЧОНОК СТАРТУЕТ. Стикеры:", STICKER_ATTACHMENTS, "===")


# ===== ПАМЯТЬ МЕЖДУ ЗАПУСКАМИ =====

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_state():
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)

state = load_state()

def remember_name(user_id, name):
    rec = state.setdefault(str(user_id), {"names": {}})
    rec["names"][name.strip().lower()] = {"date": datetime.now().isoformat()}
    state[str(user_id)] = rec
    save_state()

def find_name(user_id, name):
    rec = state.get(str(user_id), {})
    return rec.get("names", {}).get(name.strip().lower())

def months_passed(rec):
    try:
        past = datetime.fromisoformat(rec["date"])
        return (datetime.now() - past).days
    except Exception:
        return 999

# ===== ПРОВЕРКА ПОДПИСКИ =====
def is_member(user_id):
    """Возвращает True, если пользователь состоит в сообществе.
    При ошибке API пропускаем ребёнка (True), чтобы диалог не застревал."""
    try:
        result = vk.method('groups.isMember', {
            'group_id': GROUP_ID,
            'user_id': user_id
        })
        return result == 1
    except Exception as e:
        # Ошибка API: скорее всего у токена не хватает прав.
        # Пропускаем ребёнка, чтобы бот не молчал, и пишем ошибку в логи.
        print("isMember ERROR:", e)
        return True

# ===== ДИАЛОГИ =====
HELLO_YOUNG = [
    "Приветик! 🐿 Я Бельчонок — главный помощник Деда Мороза! "
    "Мы с ним прямо сейчас сидим в тёплом тереме: он пьёт чай, а я раскладываю письма. "
    "Давай напишем письмо вместе! Как тебя зовут?"
]

WELCOME_BACK = [
    "{name}!!! 🐿 Как я рад тебя видеть! Я же помню тебя — мы с тобой общались в прошлом году! "
    "Целый год прошёл, а я всё помню. Ну что, Дед Мороз уже ждал твоего нового письма! "
    "Сколько тебе теперь лет?",
    "Ой! {name}, это правда ты! 🐿 Я так и знал, что ты вернёшься! "
    "Твоё прошлогоднее письмо до сих пор лежит у Деда Мороза в шкатулке — он его хранит. "
    "Давай напишем новое! Сколько тебе теперь лет?",
]

ALREADY_WROTE = [
    "🐿 Бельчонок: Ой, {name}, мы с тобой уже переписывались — твоё письмо бережно лежит у Деда Мороза на столе! "
    "Новое напишем в следующем году, договорились? "
    "А если ты не {name}, а кто-то другой — просто напиши своё имя, и мы начнём заново. 🎄",
]

LETTERS_SMALL = [
    "Солнышко моё, {name}! Это Дед Мороз. Бельчонок только что положил твоё письмо прямо мне на стол, "
    "и я тут же отставил чашку, чтобы его прочитать. Ты мечтаешь о {wish} — прекрасное желание! "
    "Слушайся маму с папой, и всё исполнится. Твой Дед Мороз ❄️",
]

LETTERS_MIDDLE = [
    "Привет, {name}! Дед Мороз прямо за своим столом в тереме. "
    "Бельчонок только что передал мне твоё письмо, и я сразу его развернул. "
    "Тебе {age} лет и ты хочешь {wish}. Отличный выбор! "
    "Мои волшебные очки показали — ты послушный и старательный ребенок. "
    "Волшебство уже в пути! Твой Дед Мороз",
]

LETTERS_TEEN = [
    "{name}, привет! Дед Мороз пишет тебе прямо из терема. "
    "Скажу честно: письма от ребят {age} лет я получаю редко — и это было приятно. "
    "Бельчонок положил твоё письмо на стол, я прочитал: хочешь {wish}. "
    "Пожелание взял на заметку. "
    "Ты уже не маленький ребенок, но чудо не отменялось. Дед Мороз",
]

LETTERS_DEFAULT = LETTERS_MIDDLE

LETTER_SKEPTIC_TEMPLATE = (
    "{name}, здравствуй!\n\n"
    "Время летит очень быстро. Кажется, ещё совсем недавно в твоём детстве было столько ожидания "
    "Нового года, писем с желаниями и огромной радости от подарков под ёлкой.\n\n"
    "Но ты взрослеешь, и пришло время доверить тебе одну очень важную тайну.\n\n"
    "Все эти годы моими верными помощниками были твои близкие. Именно они помогали мне исполнять "
    "твои желания, готовили подарки и создавали для тебя настоящую новогоднюю сказку. Они делали это "
    "с огромной любовью, чтобы твоё детство было наполнено волшебством и верой в чудеса.\n\n"
    "А теперь пришло время и тебе стать частью этого волшебства.\n\n"
    "С этого дня я посвящаю тебя в свои помощники. Ведь есть ещё столько малышей, которые искренне "
    "верят в меня, с нетерпением ждут Нового года и мечтают о чудесах.\n\n"
    "Я доверяю тебе частичку этого волшебства. Помоги мне сохранить их веру в чудеса, радуй своих "
    "близких, делай добрые дела и создавай сказку для тех, кто рядом.\n\n"
    "Никогда не сомневайся в себе. Пусть доброта, смелость и справедливость всегда будут с тобой. "
    "Мечтай, люби и верь в лучшее.\n\n"
    "Спасибо тебе за все эти прекрасные годы, за каждое письмо, за каждое загаданное желание и за "
    "твою искреннюю веру в меня.\n\n"
    "И помни: взрослея, мы не перестаём верить в чудеса, мы просто учимся создавать их сами.\n\n"
    "Пусть в твоём сердце всегда остаётся место для сказки, сколько бы лет тебе ни было.\n\n"
    "Крепко обнимаю тебя!\n\n"
    "С любовью,\n"
    "Дедушка Мороз"
)

BELCHONOK_AGREE = [
    "🐿 Бельчонок: Дедушка Мороз надеется на тебя. "
    "Не потому что дел много, а потому что доверять хочется тем, кто уже понимает, как устроено волшебство. "
    "Спасибо, {name}. С тобой рядом оно точно не погаснет. До встречи в следующем году! 🎄",
]

FAREWELL_AFTER_LETTER = [
    "🐿 Бельчонок: Спасибо за твоё обращение в Почту Деда Мороза — каждое письмо для нас по-настоящему важно. "
    "Пусть всё задуманное обязательно сбудется. До следующего Нового года! ✨",
]

SKEPTIC_FAREWELL = (
    "🐿 Бельчонок: Я тихонько проводил письмо до тебя. "
    "Дедушка Мороз очень гордится тобой и верит, что теперь ты — настоящий хранитель волшебства. "
    "Если захочешь ему ответить — пиши, он прочитает. А пока — до встречи в следующем году! 🎄"
)

# ===== ДАЛЬШЕ КОД НЕ МЕНЯТЬ =====
sessions = {}

def send(user_id, text, attachment=None):
    params = dict(user_id=user_id, random_id=get_random_id(), message=text)
    if attachment:
        params["attachment"] = attachment
    vk.messages.send(**params)

def parse_age(text):
    digits = {"ноль": 0, "один": 1, "два": 2, "три": 3, "четыре": 4, "пять": 5,
              "шесть": 6, "семь": 7, "восемь": 8, "девять": 9, "десять": 10,
              "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14}
    t = text.lower().replace("лет", " ").replace("года", " ").replace("год", " ")
    for i in range(1, 18):
        if str(i) in t.split():
            return i
    for word, num in digits.items():
        if word in t:
            return num
    return None

def pick_group(age):
    if age is None:
        return LETTERS_DEFAULT
    if age <= 5:
        return LETTERS_SMALL
    if age <= 9:
        return LETTERS_MIDDLE
    return LETTERS_TEEN

def make_letter(name, age, wish):
    return random.choice(pick_group(age)).format(
        name=name, age=age if age is not None else "…",
        wish=wish or "волшебном подарке")

def deliver_letter(user_id, name, age, wish, is_skeptic=False):
    if is_skeptic:
        text = LETTER_SKEPTIC_TEMPLATE.format(name=name)
    else:
        text = make_letter(name, age, wish)
    send(user_id, text)
    send(user_id, "", STICKER_ATTACHMENTS.get("ng"))
    s = sessions.get(user_id)
    if s is not None and s.get("step") == "waiting_skeptic":
        send(user_id, SKEPTIC_FAREWELL, STICKER_ATTACHMENTS.get("bye"))
        s["step"] = "skeptic_reply"
    else:
        send(user_id, random.choice(FAREWELL_AFTER_LETTER), STICKER_ATTACHMENTS.get("bye"))
        if s is not None:
            s["step"] = "done"
    remember_name(user_id, name)

# ===== ГЛАВНЫЙ ЦИКЛ (неубиваемый: переживает обрывы сети) =====
while True:
    try:
        for event in longpoll.listen():
            if event.type != VkBotEventType.MESSAGE_NEW:
                continue
            msg = event.obj.message
            user_id = msg["from_id"]
            text = msg["text"].strip()

            # ===== ГЛАВНАЯ ПРОВЕРКА: ПОДПИСКА НА ГРУППУ =====

            # ================================================

            s = sessions.setdefault(user_id, {"step": "start"})

            if s["step"] == "start":
                send(user_id, random.choice(HELLO_YOUNG), STICKER_ATTACHMENTS.get("hello"))
                s["step"] = "name"
            elif s["step"] == "name":
                rec = find_name(user_id, text)
                if rec and months_passed(rec) < RESET_DAYS:
                    send(user_id, random.choice(ALREADY_WROTE).format(name=text), STICKER_ATTACHMENTS.get("already"))
                    s["step"] = "name"
                elif rec:
                    send(user_id, random.choice(WELCOME_BACK).format(name=text), STICKER_ATTACHMENTS.get("welcome"))
                    s["name"] = text
                    s["step"] = "age"
                else:
                    s["name"] = text
                    send(user_id, f"{text}! Красивое имя 🐿 А сколько тебе лет?")
                    s["step"] = "age"
            elif s["step"] == "age":
                age = parse_age(text)
                if age is None:
                    send(user_id, "Ой, я маленький и не понял 🙂 Напиши, пожалуйста, просто цифрой, сколько тебе лет.")
                    continue
                s["age"] = age
                send(user_id, "Записал! А теперь скажи Бельчонку: что ты хочешь получить на Новый год?")
                s["step"] = "wish"
            elif s["step"] == "wish":
                wish_text = text.lower()

                if any(phrase in wish_text for phrase in ["не верю", "я не верю", "не верю в деда мороза", "ты не настоящий"]):
                    send(user_id, "🐿 Бельчонок: Тише… я сейчас тихонько пошепчу Деду Морозу. "
                                  "Он очень хотел бы тебе кое‑что сказать — не как про сказку, а как про самое настоящее волшебство. "
                                  "Подожди минутку, он берёт перо… 🎄",
                                  STICKER_ATTACHMENTS.get("hush"))
                    delay = random.choice(PAUSE_MINUTES) * 60
                    threading.Timer(delay, deliver_letter,
                                    args=(user_id, s["name"], s.get("age"), text, True)).start()
                    s["step"] = "waiting_skeptic"
                else:
                    s["wish"] = text
                    send(user_id, "Звучит как идеальный подарок! 🎧 Сейчас аккуратно всё запишу… ✏️📜")
                    send(user_id, "Готово! Прямо сейчас кладу письмо на стол Деду Морозу. 🎄",
                                  STICKER_ATTACHMENTS.get("run"))
                    send(user_id, "Он берёт перо, поправляет очки и начинает сочинять для тебя поздравление… "
                                  "Подожди немножко — он пишет от руки, чтобы было по-настоящему! 🙂",
                                  STICKER_ATTACHMENTS.get("write"))
                    delay = random.choice(PAUSE_MINUTES) * 60
                    threading.Timer(delay, deliver_letter,
                                    args=(user_id, s["name"], s.get("age"), text, False)).start()
                    s["step"] = "waiting"
            elif s["step"] == "waiting":
                send(user_id, "Тише-тише… Дед Мороз как раз выводит строчку про твой подарок. "
                              "Ещё чуть-чуть, и он допишет! 🙂",
                              STICKER_ATTACHMENTS.get("hush"))
            elif s["step"] == "waiting_skeptic":
                agree_phrases = [
                    "хорошо", "ладно", "я помогу", "я согласен", "я буду помощником",
                    "давай помогу", "согласен", "ок", "окей", "да"
                ]
                if any(phrase in text.lower() for phrase in agree_phrases):
                    send(user_id, random.choice(BELCHONOK_AGREE).format(name=s.get("name", "")), STICKER_ATTACHMENTS.get("bye"))
                    s["step"] = "done"
                else:
                    send(user_id, "Тише-тише… Дед Мороз как раз дописывает последнюю строчку. "
                                  "Ещё чуть-чуть! 🎄")
            elif s["step"] == "skeptic_reply":
                agree_phrases = [
                    "хорошо", "ладно", "я помогу", "я согласен", "я буду помощником",
                    "давай помогу", "согласен", "ок", "окей", "да"
                ]
                if any(phrase in text.lower() for phrase in agree_phrases):
                    send(user_id, random.choice(BELCHONOK_AGREE).format(name=s.get("name", "")), STICKER_ATTACHMENTS.get("bye"))
                else:
                    send(user_id, "🐿 Бельчонок: я всё передам Дедушке, он будет очень рад любым твоим словам! "
                                  "До встречи в следующем году! 🎄",
                                  STICKER_ATTACHMENTS.get("bye"))
                s["step"] = "done"
            else:
                if text.lower() in ("привет", "здравствуй", "начать", "ещё", "еще"):
                    s["step"] = "start"
                    send(user_id, random.choice(HELLO_YOUNG), STICKER_ATTACHMENTS.get("hello"))
                else:
                    send(user_id, "Бельчонок уже передал твоё письмо Деду Морозу 🙂 "
                                  "Напиши «привет», чтобы сочинить новое!")
    except requests.exceptions.ReadTimeout:
        # Сеть моргнула — просто продолжаем слушать дальше
        continue
    except Exception as e:
        print("СБОЙ ЦИКЛА:", e)
        time.sleep(5)
