"""Бот-ассистент: статусы проверки домашки Яндекс Практикума в Telegram."""
import logging
import os
import sys
import time

import requests
import telegram

from dotenv import load_dotenv

load_dotenv()

PRACTICUM_TOKEN = os.getenv("PRACTICUM_TOKEN")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

RETRY_PERIOD = 600
RETRY_TIME = RETRY_PERIOD
ENDPOINT = "https://practicum.yandex.ru/api/user_api/homework_statuses/"
HEADERS = {"Authorization": f"OAuth {PRACTICUM_TOKEN}"}

VERDICTS = {
    "approved": "Работа проверена: ревьюеру всё понравилось. Ура!",
    "reviewing": "Работа взята на проверку ревьюером.",
    "rejected": "Работа проверена: в ней нашлись ошибки.",
}

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s, %(levelname)s, %(message)s, %(funcName)s",
)
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler(stream=sys.stdout)
logger.addHandler(handler)

MISSING_TOKENS = (
    ("TELEGRAM_TOKEN", "TELEGRAM_TOKEN"),
    ("PRACTICUM_TOKEN", "PRACTICUM_TOKEN"),
    ("TELEGRAM_CHAT_ID", "TELEGRAM_CHAT_ID"),
)


def get_api_answer(current_timestamp):
    """Делает запрос к API Практикума и возвращает JSON-ответ."""
    timestamp = current_timestamp or int(time.time())
    params = {"from_date": timestamp}
    try:
        response = requests.get(ENDPOINT, headers=HEADERS, params=params)
    except requests.RequestException as error:
        raise ConnectionError(f"Ошибка запроса к API: {error}")
    if response.status_code != 200:
        raise ConnectionError(
            f"Эндпоинт {ENDPOINT} недоступен. "
            f"Код ответа API: {response.status_code}"
        )
    return response.json()


def check_response(response):
    """Проверяет ответ API и возвращает список домашних работ."""
    if not isinstance(response, dict):
        raise TypeError("Ответ API должен быть словарём")
    if "homeworks" not in response:
        raise KeyError("В ответе API нет ключа homeworks")
    homeworks = response.get("homeworks")
    if not isinstance(homeworks, list):
        raise TypeError("homeworks должен быть списком")
    return homeworks


def parse_status(homework):
    """Извлекает статус работы и возвращает сообщение для Telegram."""
    if "homework_name" not in homework:
        raise KeyError("В ответе API нет ключа homework_name")
    homework_name = homework.get("homework_name")
    homework_status = homework.get("status")
    if homework_status not in VERDICTS:
        raise KeyError(f"Неизвестный статус работы: {homework_status}")
    verdict = VERDICTS[homework_status]
    return (
        f"Изменился статус проверки работы «{homework_name}». "
        f"{verdict}"
    )


def send_message(bot, message):
    """Отправляет сообщение в чат Telegram, ошибку пишет в лог."""
    try:
        bot.send_message(TELEGRAM_CHAT_ID, message)
        logger.info(f"Сообщение отправлено: {message}")
        return True
    except telegram.error.TelegramError as error:
        logger.error(f"Сбой при отправке сообщения: {error}")
        return False


def check_tokens():
    """Проверяет доступность переменных окружения с токенами.

    Если хотя бы один токен не задан, завершает программу.
    """
    missing = [
        name for env_name, name in MISSING_TOKENS if not globals()[env_name]
    ]
    for name in missing:
        logger.critical(f"Отсутствует {name}, программа прервана")
    if missing:
        sys.exit(f"Отсутствует {missing[0]}")


def process_response(bot, current_timestamp, last_message):
    """Выполняет один запрос к API и обрабатывает его результат.

    Возвращает пару (current_timestamp, last_message) после обработки.
    """
    try:
        response = get_api_answer(current_timestamp)
        homeworks = check_response(response)
        if not homeworks:
            logger.debug("Новые статусы в ответе API отсутствуют")
        for homework in homeworks:
            message = parse_status(homework)
            if send_message(bot, message):
                last_message = message
                current_timestamp = int(time.time())
            else:
                time.sleep(RETRY_PERIOD)
    except Exception as error:
        message = f"Сбой в работе программы: {error}"
        logger.error(message, exc_info=True)
        if message != last_message:
            send_message(bot, message)
            last_message = message
    finally:
        time.sleep(RETRY_PERIOD)
    return current_timestamp, last_message


def main():
    """Основная логика работы бота."""
    check_tokens()
    bot = telegram.Bot(token=TELEGRAM_TOKEN)
    current_timestamp = int(time.time())
    last_message = ""

    while True:
        current_timestamp, last_message = process_response(
            bot, current_timestamp, last_message
        )


if __name__ == "__main__":
    main()
