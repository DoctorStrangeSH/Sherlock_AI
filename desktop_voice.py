"""Per-chat style preferences from the owner's own messages, without a text archive."""
from collections import Counter
import re
from statistics import median
import time

from desktop_brain import PRIVATE, HANDOFF
from desktop_profile import uid

MINIMUM = 3
WINDOW = 40
DAYS = 90
MAX_PEERS = 250
# Only these closed-vocabulary features may enter the style prompt.
WORDS = ("привет", "приветик", "доброго дня", "добрый день", "доброе утро", "добрый вечер",
         "здравствуйте", "здравствуй", "приветствую", "салют", "хай", "ку", "здорово",
         "поехали", "погнали", "пошли", "продолжай", "продолжаем", "погнали дальше", "ахаха", "ахах", "хаха", "лол", "давай", "давайте", "го", "ладно", "ок", "окей", "окии",
         "ага", "угу", "ну да", "слушай", "кстати", "вообще", "в общем", "если что",
         "честно говоря", "как думаешь", "на самом деле", "прикольно", "класс", "кайф",
         "круто", "супер", "отлично", "красота", "огонь", "спасибо", "спасибки", "спс",
         "благодарю", "пожалуйста", "плиз", "будьте добры", "подскажите", "подскажи",
         "прошу", "хорошего дня", "доброй ночи", "спокойной ночи", "до связи", "пока")
EXPRESSIONS = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, WORDS)) + r")(?!\w)")
FACES = re.compile(r"[:;=]-?\){1,3}|\){1,3}(?!\w)|[😀😃😄😁😆😅😂🤣🙂🙃😉😊🥰😍🤗😏😎🤔😌😋😜🤭🥹🫶🤝👍🙏🔥💪✨👏👌🚀❤💜💚💙💕🥲😇😬🤷🙈😹]")
FUN = re.compile(r"\b(?:[ах]+ха|[ах]+хах|хех|лол|кек|lol)\b|[😂🤣😅😹😆]", re.I)
SKIP = re.compile(r"@|(?:https?://|www\.|t\.me/)|(?:\d[ -]?){5}|^[/!.][a-zа-я]|^sherlock\s*·", re.I)


def features(text):
    if not isinstance(text, str):
        return None
    text = text.strip()
    if (not 2 <= len(text) <= 1200 or PRIVATE.search(text) or HANDOFF.search(text)
            or SKIP.search(text) or not re.search("[а-яёa-z]", text, re.I)):
        return None
    lower = text.lower()
    tokens = re.findall(r"[а-яёa-z]+", lower)
    casual = re.search(r"\b(ты|теб[яе]|тобой|тво[ийяёе]|можешь|подскажи|давай|смотри|приветик)\b", lower)
    formal = re.search(r"\b(вы|вас|вам|вами|ваш[аиуе]?|можете|подскажите|давайте|здравствуйте)\b", lower)
    return dict(words=len(tokens), small=text[0].islower(), question="?" in text, bang="!" in text,
                stop=text.endswith("."), funny=bool(FUN.search(lower)),
                stretched=bool(re.search(r"([аеёиоуыэюяaeiou])\1{2,}", lower)),
                multiple=bool(re.search(r"[!?]{2,}", text)),
                form=int(bool(formal)) - int(bool(casual)),
                phrases=list(dict.fromkeys(EXPRESSIONS.findall(lower)))[:5],
                faces=list(dict.fromkeys(FACES.findall(text)))[:3])


def summarize(samples):
    n = len(samples)
    if n < MINIMUM:
        return [], ""
    def hits(key):
        return sum(s[key] for s in samples)
    def common(key, count):
        tally = Counter(x for s in samples for x in s[key])
        return [v for v, freq in tally.most_common(count) if freq >= 2]
    tags = []
    formal = hits("form") >= 2
    if formal:
        tags.append("на «вы»")
    elif hits("form") <= -2:
        tags.append("на «ты»")
    length = median(s["words"] for s in samples)
    tags.append("коротко, в одну фразу" if length <= 7 else
                "1–2 предложения" if length <= 18 else "развёрнутые ответы")
    if hits("small") >= n*.75:
        tags.append("обычно со строчной буквы")
    if hits("stop") >= n*.6:
        tags.append("точка в конце фразы")
    elif hits("stop") == 0:
        tags.append("обычно без точки в конце")
    if hits("bang") >= n*.4:
        tags.append("часто с восклицанием")
    if hits("stretched") >= max(2, n*.15):
        tags.append("иногда растягивает гласные")
    if hits("multiple") >= max(2, n*.2):
        tags.append("иногда удваивает знаки ! и ?")
    if hits("funny") >= max(2, n*.2):
        tags.append("лёгкие шутки, когда уместно")
    if hits("question") >= n*.45:
        tags.append("любит встречные вопросы")
    faces = common("faces", 2)
    if faces:
        tags.append("смайлы " + " ".join(faces))
    elif not any(s["faces"] for s in samples):
        tags.append("без эмодзи")
    phrases = common("phrases", 4)
    if phrases:
        tags.append("любимые слова «" + "», «".join(phrases) + "»")
    instruction = ("Манера владельца только в этом диалоге — " + ", ".join(tags) +
                   ". Пиши в этой манере от первого лица, без подписи. Не сообщай о профиле. "
                   "Не повторяй приветствие в середине диалога. Не вставляй все привычные слова сразу. "
                   "Подстраивай юмор под настроение разговора, без шуток в серьёзных ситуациях. "
                   "Не выдумывай личные отношения, переживания, общие воспоминания или обещания.")
    return tags, instruction


def simulated(lines):
    examples = [features(s) for s in lines.splitlines()[:WINDOW]]
    return summarize([f for f in examples if f])


class Voices:
    """Mutated under the same lock as the Telegram event cursor."""
    def __init__(self, data):
        data["config"].setdefault("adapt", False)
        self.data = data
        self.expired = False
        self.rows = data.setdefault("voices", {})
        self.prune()

    def prune(self):
        cutoff = time.time() - DAYS*86400
        for key, row in list(self.rows.items()):
            before = len(row["samples"])
            row["samples"] = [s for s in row["samples"] if s["at"] >= cutoff]
            self.expired |= before != len(row["samples"])
            if not row["samples"] and row["enabled"]:
                del self.rows[key]

    def observe(self, m):
        bot = self.data["bot"]
        owner = bot.get("owner")
        sender, chat = m.get("from") or {}, m.get("chat") or {}
        peer = str(chat.get("id"))
        if (not self.data["config"]["adapt"] or not owner or not bot.get("linked")
                or not bot.get("cid") or m.get("business_connection_id") != bot["cid"]
                or sender.get("id") != owner or sender.get("is_bot") or chat.get("type") != "private"
                or chat.get("id", 0) <= 0 or chat["id"] in (owner, 777000)
                or not m.get("message_id") or not 0 <= time.time()-m.get("date", 0) <= 300
                or m["date"] < self.data.get("adapt_since", 0)
                or any(m.get(k) for k in ("sender_business_bot", "via_bot", "forward_origin",
                       "is_automatic_forward", "has_protected_content", "sender_chat", "external_reply"))):
            return
        f = features(m.get("text"))
        if not f:
            return
        self.prune()
        if peer not in self.rows and len(self.rows) >= MAX_PEERS:
            active = [k for k in self.rows if self.rows[k]["enabled"]]
            if not active:
                return
            del self.rows[min(active, key=lambda k: self.rows[k]["updated"])]
        row = self.rows.setdefault(peer, dict(id=uid(), enabled=True, samples=[]))
        if not row["enabled"] or any(s["mid"] == m["message_id"] for s in row["samples"]):
            return
        name = " ".join(filter(None, (chat.get("first_name"), chat.get("last_name"))))
        row["name"] = " ".join(name.split())[:55] or "Собеседник"
        row["handle"] = (chat.get("username") or "")[:40]
        row["updated"] = time.time()
        row["samples"].append(dict(mid=m["message_id"], at=m["date"], **f))
        row["samples"] = row["samples"][-WINDOW:]

    def forget_messages(self, peer, ids):
        row = self.rows.get(peer)
        if row:
            row["samples"] = [s for s in row["samples"] if s["mid"] not in ids]
            self.prune()

    def instruction(self, peer):
        self.prune()
        row = self.rows.get(peer)
        if row and row["enabled"] and self.data["config"]["adapt"]:
            return summarize(row["samples"])[1]
        return ""

    def describe(self):
        self.prune()
        return [dict(id=r["id"], name=r["name"], handle=r["handle"], enabled=r["enabled"],
                     count=len(r["samples"]), tags=summarize(r["samples"])[0])
                for r in sorted(self.rows.values(), key=lambda r: -r["updated"])]

    def find(self, token):
        return next((key for key, row in self.rows.items() if token == row["id"]), None)
