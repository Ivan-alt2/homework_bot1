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
ENDPOINT = "https://practicum.yandex.ru/api/user_api/homework_statuses/"
HEADERS = {"Authorization": f"OAuth {PRACTICUM_TOKEN}"}

HOMEWORK_VERDICTS = {
    "approved": "Работа проверена: ревьюеру всё понравилось. Ура!",
    "reviewing": "Работа взята на проверку ревьюером.",
    "rejected": "Работа проверена: у ревьюера есть замечания.",
}

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s, %(levelname)s, %(message)s, %(funcName)s",
)
logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler(stream=sys.stdout)
logger.addHandler(handler)

NOTHING_NEW = "Ничего нового не произошло"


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
    if homework_status not in HOMEWORK_VERDICTS:
        raise KeyError(f"Неизвестный статус работы: {homework_status}")
    return (
        f'Изменился статус проверки работы "{homework_name}". '
        f"{HOMEWORK_VERDICTS[homework_status]}"
    )


def send_message(bot, message):
    """Отправляет сообщение в чат Telegram, ошибку пишет в лог."""
    try:
        bot.send_message(TELEGRAM_CHAT_ID, message)
        logger.debug(f"Успешно отправлено сообщение: {message}")
        return True
    except telegram.error.TelegramError as error:
        logger.error(f"Сбой при отправке сообщения: {error}")
        return False


def check_tokens():
    """Проверяет доступность обязательных переменных окружения."""
    if all([PRACTICUM_TOKEN, TELEGRAM_TOKEN, TELEGRAM_CHAT_ID]):
        return True
    logger.critical("Отсутствуют обязательные переменные окружения")
    return False


def main():
    """Основная логика работы бота."""
    if not check_tokens():
        sys.exit("Отсутствуют обязательные переменные окружения")

    bot = telegram.Bot(token=TELEGRAM_TOKEN)
    current_timestamp = int(time.time())
    last_message = ""

    while True:
        try:
            response = get_api_answer(current_timestamp)
            homeworks = check_response(response)
            if homeworks:
                message = parse_status(homeworks[0])
            else:
                message = NOTHING_NEW
            if message != last_message:
                sent = send_message(bot, message)
                if not sent:
                    logger.error("Сбой при отправке сообщения в Telegram")
                last_message = message
            else:
                logger.info(message)
        except Exception as error:
            message = f"Сбой в работе программы: {error}"
            logger.error(message, exc_info=True)
            if message != last_message:
                sent = send_message(bot, message)
                if not sent:
                    logger.error("Сбой при отправке сообщения в Telegram")
                last_message = message
        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == "__main__":
    main()
