"""Бот «Статусы Практикума → Telegram».

Как работает:
  1. раз в пару минут открывает почту по IMAP и смотрит новые письма
     от Яндекс Практикума;
  2. письмо с темой про проверку («Ваш проект проверен» и похожие)
     превращает в короткое сообщение: принято или вернуть на доработку;
  3. отправляет это сообщение в Telegram.

Первый запуск: бот запоминает все старые письма и ничего не шлёт —
уведомления приходят только за новые. Чтобы бот узнал, кому писать,
нужно один раз нажать /start в чате с ботом.

Настройки лежат в config.json рядом с этим файлом.
"""
import imaplib
import json
import email
import re
import sys
import time
import urllib.parse
import urllib.request
from email.header import decode_header
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
CONFIG_PATH = FOLDER / "config.json"
STATE_PATH = FOLDER / "state.json"
LOG_PATH = FOLDER / "bot.log"

POLL_SECONDS = 90          # как часто проверять почту
START_WAIT_SECONDS = 10    # как часто спрашивать Telegram, пока нет /start

# тема письма, которая считается результатом проверки
REVIEW_MARK = "провер"

# фразы в письме → что показать человеку
VERDICTS = [
    ("критических замечаний нет", "✅ Принято — критических замечаний нет"),
    ("кое-что нужно поправить", "🔧 Вернули на доработку — нужно поправить"),
    ("работа принята", "✅ Работа принята"),
    ("работа не принята", "❌ Работа не принята"),
    ("вернули на доработку", "🔧 Вернули на доработку"),
]


def log(msg: str) -> None:
    """Пишет строку с временем в консоль и в файл bot.log."""
    line = time.strftime("[%d.%m %H:%M:%S] ") + msg
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_json(path: Path, default):
    """Читает JSON-файл, а при ошибке возвращает значение по умолчанию."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, data) -> None:
    """Сохраняет данные в JSON-файл с отступами и кириллицей как есть."""
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8")


def telegram_api(token: str, method: str, params: dict | None = None,
                 timeout: int = 30):
    """Вызывает метод Bot API и возвращает разобранный JSON-ответ."""
    url = f"https://api.telegram.org/bot{token}/{method}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def telegram_send(token: str, chat_id: int, text: str) -> None:
    """Отправляет текст в чат chat_id через sendMessage."""
    telegram_api(token, "sendMessage", {
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    })


def decode_header_value(raw) -> str:
    """Декодирует заголовок письма (Subject, From) в читаемый текст."""
    out = []
    for part, enc in decode_header(raw or ""):
        out.append(part.decode(enc or "utf-8", errors="replace")
                   if isinstance(part, bytes) else part)
    return "".join(out).strip()


def mail_text(msg) -> str:
    """Достаёт текст письма: чистый текст или очищенный HTML."""
    import html as html_lib
    chunks = []
    parts = msg.walk() if msg.is_multipart() else [msg]
    for p in parts:
        ct = p.get_content_type()
        if ct not in ("text/plain", "text/html"):
            continue
        try:
            payload = p.get_payload(decode=True) or b""
            s = payload.decode(p.get_content_charset() or "utf-8",
                               errors="replace")
        except Exception:  # noqa: BLE001
            continue
        if ct == "text/html":
            s = re.sub(r"<(style|script).*?</\1>", " ", s, flags=re.S | re.I)
        chunks.append(s)
    text = "\n".join(chunks)
    text = html_lib.unescape(text)              # &#847;, &zwnj;, &nbsp;…
    text = re.sub(r"<[^>]+>", " ", text)        # html-теги
    for ch in "\u00a0\u200b\u200c\u200d\u2060\ufeff\u00ad":
        text = text.replace(ch, " ")
    return re.sub(r"\s+", " ", text).strip()


def fmt_date(msg) -> str:
    """Возвращает дату письма из заголовка Date без скобок с зоной."""
    raw = msg.get("Date", "")
    return raw.split("(")[0].strip() if raw else ""


def build_message(msg) -> str:
    """Собирает текст уведомления для Telegram из одного письма."""
    verdict = ""
    low = mail_text(msg).lower()
    for key, label in VERDICTS:
        if key in low:
            verdict = label
            break
    subject = decode_header_value(msg.get("Subject"))
    lines = ["📬 Яндекс Практикум"]
    if verdict:
        lines.append(verdict)
    lines.append(f"Тема письма: {subject or '(без темы)'}")
    if fmt_date(msg):
        lines.append(f"Дата: {fmt_date(msg)}")
    return "\n".join(lines)


def check_mail(cfg, seen: set) -> list:
    """Возвращает список готовых сообщений по новым письмам."""
    box = imaplib.IMAP4_SSL(cfg["imap_host"], int(cfg["imap_port"]))
    box.login(cfg["email"], cfg["app_password"])
    box.select("INBOX")

    typ, data = box.uid("search", None, f'FROM "{cfg["sender"]}"')
    uids = (data[0].split() if typ == "OK" else [])
    messages = []
    for uid in uids:
        uid_s = uid.decode()
        if uid_s in seen:
            continue
        typ, d = box.uid("fetch", uid, "(BODY.PEEK[])")
        if typ != "OK" or not d or not d[0]:
            continue
        msg = email.message_from_bytes(d[0][1])
        subject = decode_header_value(msg.get("Subject")).lower()
        if cfg.get("only_reviews", True) and REVIEW_MARK not in subject:
            continue
        messages.append((uid_s, build_message(msg)))
    box.logout()
    return messages


def wait_for_start(cfg):
    """Смотрит обновления бота и ищет команду /start."""
    try:
        answer = telegram_api(cfg["token"], "getUpdates",
                              {"timeout": 0, "allowed_updates": "message"})
    except Exception as e:  # noqa: BLE001
        log(f"⚠ Telegram недоступен: {e}")
        return None
    for update in reversed(answer.get("result", [])):
        msg = update.get("message") or {}
        text = (msg.get("text") or "").strip().lower()
        if text.startswith("/start"):
            return msg["chat"]["id"]
    return None


def remember_old_letters(cfg, seen: set) -> None:
    """При первом запуске отмечает все текущие письма как просмотренные."""
    for uid_s, _ in check_mail(cfg, set()):
        seen.add(uid_s)
    save_json(STATE_PATH, {"seen": sorted(seen), "chat_id": None})
    log(f"Первый запуск: отметил {len(seen)} писем как старые, "
        "уведомления будут только за новые")


def connect_to_chat(cfg, seen: set):
    """Ждёт /start от пользователя и подключается к его чату."""
    chat_id = wait_for_start(cfg)
    if chat_id is None:
        print("⏳ Открой чат с ботом в Telegram и нажми /start",
              flush=True)
        time.sleep(START_WAIT_SECONDS)
        return None
    save_json(STATE_PATH, {"seen": sorted(seen), "chat_id": chat_id})
    telegram_send(cfg["token"], chat_id,
                  "🔔 Бот включён. Буду присылать сообщения, "
                  "когда Практикум проверит твою работу.")
    log(f"Подключился к чату {chat_id}")
    return chat_id


def send_new_letters(cfg, seen: set, chat_id: int) -> None:
    """Проверяет почту и отправляет новые письма в чат."""
    for uid_s, text in check_mail(cfg, seen):
        telegram_send(cfg["token"], chat_id, text)
        seen.add(uid_s)
        save_json(STATE_PATH, {"seen": sorted(seen), "chat_id": chat_id})
        verdict = text.splitlines()[1] if len(text.splitlines()) > 1 else ""
        log(f"отправил письмо {uid_s}: {verdict}")


def load_config():
    """Читает config.json и подсказывает, если файла с токеном нет."""
    cfg = load_json(CONFIG_PATH, None)
    if not cfg or "token" not in cfg:
        print("Нет config.json с токеном рядом с bot.py")
        return None
    return cfg


def token_ok(cfg) -> bool:
    """Проверяет токен бота через getMe и пишет результат в лог."""
    try:
        me = telegram_api(cfg["token"], "getMe")["result"]
        log(f"🤖 Бот подключён: @{me.get('username')}")
        return True
    except Exception as e:  # noqa: BLE001
        log(f"❌ Токен бота не работает: {e}")
        return False


def first_run(cfg, seen: set) -> None:
    """При первом запуске отмечает старые письма, не отправляя их."""
    try:
        remember_old_letters(cfg, seen)
    except Exception as e:  # noqa: BLE001
        log(f"⚠ Почта пока не открылась: {e}")


def run_loop(cfg, seen: set, chat_id) -> None:
    """Крутит основной цикл: ждёт /start и шлёт новые письма."""
    while True:
        if chat_id is None:
            chat_id = connect_to_chat(cfg, seen)
            if chat_id is None:
                continue
        try:
            send_new_letters(cfg, seen, chat_id)
        except KeyboardInterrupt:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"⚠ ошибка проверки почты: {e}")
        time.sleep(int(cfg.get("poll_seconds", POLL_SECONDS)))


def main() -> int:
    """Проверяет настройки и запускает бесконечный цикл бота."""
    cfg = load_config()
    if cfg is None:
        return 1

    state = load_json(STATE_PATH, {"seen": [], "chat_id": None})
    seen: set = set(state.get("seen", []))
    chat_id = state.get("chat_id")

    if not token_ok(cfg):
        return 1

    if not seen:
        first_run(cfg, seen)

    run_loop(cfg, seen, chat_id)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nОстановлено.")
        sys.exit(0)
