"""Бот-ассистент: статусы проверки домашки Яндекс Практикума в Telegram."""

import logging
import logging.handlers
import os
import sys
import time
from http import HTTPStatus
from typing import Any, Dict, List, Tuple

import requests
import telebot
from dotenv import load_dotenv

from exceptions import (
    DataStructureError,
    PracticumAPIError,
    UnknownStatusError,
)

load_dotenv()

PRACTICUM_TOKEN = os.getenv("PRACTICUM_TOKEN")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

ENDPOINT = "https://practicum.yandex.ru/api/user_api/homework_statuses/"
RETRY_PERIOD = 600
REQUEST_TIMEOUT = 10

HEADERS = {"Authorization": f"OAuth {PRACTICUM_TOKEN}"}

HOMEWORK_VERDICTS = {
    "approved": "Работа проверена: ревьюеру всё понравилось. Ура!",
    "reviewing": "Работа взята на проверку ревьюером.",
    "rejected": "Работа проверена: у ревьюера есть замечания.",
}

NO_CHANGES_MESSAGE = "Об отсутствии изменений."


def check_tokens() -> bool:
    """Проверяет наличие всех необходимых переменных окружения."""
    required_variables = {
        "PRACTICUM_TOKEN": PRACTICUM_TOKEN,
        "TELEGRAM_TOKEN": TELEGRAM_TOKEN,
        "TELEGRAM_CHAT_ID": TELEGRAM_CHAT_ID,
    }

    missing_variables = [
        variable_name
        for variable_name, variable_value in required_variables.items()
        if not variable_value
    ]

    if missing_variables:
        logging.critical(
            "Отсутствует обязательная переменная окружения: %s",
            ", ".join(missing_variables),
        )
        return False

    logging.info("Все переменные окружения успешно загружены.")
    return True


def get_api_answer(timestamp: int) -> Dict[str, Any]:
    """Отправляет GET-запрос к API Практикума и возвращает JSON-ответ."""
    params = {"from_date": timestamp}

    try:
        response = requests.get(
            ENDPOINT,
            headers=HEADERS,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as error:
        raise PracticumAPIError(
            "Не удалось соединиться с API",
            endpoint=ENDPOINT,
        ) from error

    if response.status_code != HTTPStatus.OK:
        raise PracticumAPIError(
            "API недоступен",
            status_code=response.status_code,
            endpoint=ENDPOINT,
        )

    try:
        return response.json()
    except ValueError as error:
        raise PracticumAPIError(
            "Неверный формат ответа от API",
            endpoint=ENDPOINT,
        ) from error


def check_response(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Проверяет ответ API и возвращает список работ."""
    if not isinstance(data, dict):
        raise TypeError("Ответ API не является словарем")

    if "homeworks" not in data:
        raise DataStructureError('В ответе API отсутствует ключ "homeworks"')

    if "current_date" not in data:
        raise DataStructureError(
            'В ответе API отсутствует ключ "current_date"'
        )

    homeworks = data["homeworks"]
    if not isinstance(homeworks, list):
        raise TypeError(
            f"homeworks не список, а {type(homeworks).__name__}"
        )

    return homeworks


def parse_status(work: Dict[str, Any]) -> str:
    """Извлекает статус одной работы и возвращает сообщение для Telegram."""
    if not isinstance(work, dict):
        raise DataStructureError("Ожидался словарь одной работы")

    status = work.get("status")
    homework_name = work.get("homework_name")

    if status is None:
        raise DataStructureError(
            "В данных работы отсутствует обязательный ключ 'status'"
        )

    if homework_name is None:
        raise DataStructureError(
            "В данных работы отсутствует обязательный ключ 'homework_name'"
        )

    verdict = HOMEWORK_VERDICTS.get(status)
    if verdict is None:
        raise UnknownStatusError(
            f"Статус '{status}' не задокументирован в API Практикума",
            received_status=status,
        )

    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def send_message(bot: telebot.TeleBot, message: str) -> bool:
    """Отправляет сообщение в Telegram. Возвращает True при успехе."""
    try:
        bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=message)
    except (
        telebot.apihelper.ApiTelegramException,
        requests.RequestException,
    ) as error:
        logging.error("Не удалось отправить сообщение в Telegram: %s", error)
        return False
    else:
        logging.debug(
            "Сообщение успешно отправлено в чат %s: %s",
            TELEGRAM_CHAT_ID,
            message[:100],
        )
        return True


def process_results(
    bot: telebot.TeleBot,
    api_answer: Dict[str, Any],
    last_sent_message: str,
    last_timestamp: int,
) -> Tuple[str, int]:
    """Обрабатывает ответ API: отправляет статус и обновляет метку времени.

    Возвращает последнее отправленное сообщение и метку времени.
    Оба значения меняются только после успешной отправки.
    """
    homeworks = api_answer["homeworks"]

    if homeworks:
        message = parse_status(homeworks[0])
    else:
        message = NO_CHANGES_MESSAGE

    if message == last_sent_message:
        return last_sent_message, last_timestamp

    if not send_message(bot, message):
        return last_sent_message, last_timestamp

    new_timestamp = api_answer.get("current_date", last_timestamp)
    if isinstance(new_timestamp, int):
        last_timestamp = max(last_timestamp, new_timestamp)

    return message, last_timestamp


def main():
    """Основная логика работы бота."""
    if not check_tokens():
        sys.exit("Отсутствуют обязательные переменные окружения.")

    bot = telebot.TeleBot(token=TELEGRAM_TOKEN)
    logging.info("Бот запущен. Начинаем периодическую проверку статусов.")

    last_timestamp = int(time.time())
    last_sent_message = ""

    while True:
        try:
            api_answer = get_api_answer(last_timestamp)
            check_response(api_answer)
            last_sent_message, last_timestamp = process_results(
                bot,
                api_answer,
                last_sent_message,
                last_timestamp,
            )
        except Exception as error:
            logging.exception("Сбой в работе программы: %s", error)
            error_message = f"Сбой в работе программы: {error}"
            if error_message != last_sent_message:
                send_message(bot, error_message)
                last_sent_message = error_message
        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.handlers.RotatingFileHandler(
                filename="program.log",
                mode="a",
                maxBytes=5_000_000,
                backupCount=5,
                encoding="utf-8",
            ),
        ],
    )
    main()
