import json
import logging
import os
import time
from http import HTTPStatus
from logging.handlers import RotatingFileHandler

import requests
import telegram
from dotenv import load_dotenv

load_dotenv()

PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}

HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.',
}

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)
handler = RotatingFileHandler(
    'program.log', maxBytes=50000000, backupCount=5, encoding='utf-8')
formatter = logging.Formatter(
    '%(asctime)s, %(levelname)s, %(message)s, %(name)s')
handler.setFormatter(formatter)
logger.addHandler(handler)


def check_tokens():
    """Проверяет доступность переменных окружения."""
    tokens = {
        'PRACTICUM_TOKEN': PRACTICUM_TOKEN,
        'TELEGRAM_TOKEN': TELEGRAM_TOKEN,
        'TELEGRAM_CHAT_ID': TELEGRAM_CHAT_ID,
    }
    missing = [name for name, value in tokens.items() if not value]
    if missing:
        logger.critical(f'Отсутствуют переменные окружения: {missing}')
        return False
    logger.debug('Все токены получены успешно')
    return True


def send_message(bot, message):
    """Отправляет сообщение в Telegram-чат."""
    try:
        logger.info('Отправляется сообщение в Telegram')
        bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=message)
        logger.debug('Сообщение успешно отправлено')
        return True
    except telegram.error.TelegramError as error:
        logger.error(f'Ошибка отправки сообщения: {error}')
        return False


def get_api_answer(timestamp):
    """Делает запрос к единственному эндпоинту API-сервиса."""
    payload = {'from_date': timestamp}
    logger.info(f'Запрос к API: {ENDPOINT}, from_date={timestamp}')
    try:
        response = requests.get(ENDPOINT, headers=HEADERS, params=payload)
    except requests.exceptions.RequestException as error:
        raise ConnectionError(f'Сбой при запросе к API: {error}')
    if response.status_code != HTTPStatus.OK:
        raise requests.exceptions.HTTPError(
            f'API вернул код {response.status_code}, '
            f'ожидался {HTTPStatus.OK}'
        )
    try:
        return response.json()
    except json.JSONDecodeError as error:
        raise ValueError(f'Не удалось разобрать JSON: {error}')


def check_response(response):
    """Проверяет ответ API на соответствие документации."""
    if not isinstance(response, dict):
        raise TypeError('Ответ API не является словарём')
    if 'homeworks' not in response:
        raise KeyError('В ответе API нет ключа "homeworks"')
    if not isinstance(response['homeworks'], list):
        raise TypeError('Домашние работы в ответе API не список')
    logger.debug(f'Получен список из {len(response["homeworks"])} работ')
    return response['homeworks']


def parse_status(homework):
    """Извлекает из информации о домашней работе её статус."""
    logger.debug('Начало парсинга статуса работы')
    homework_name = homework.get('homework_name')
    homework_status = homework.get('status')
    if not homework_name or not homework_status:
        raise KeyError('В ответе API отсутствует имя работы или статус')
    verdict = HOMEWORK_VERDICTS.get(homework_status)
    if not verdict:
        raise ValueError(
            f'Недокументированный статус домашней работы - '
            f'{homework_status}'
        )
    return (f'Изменился статус проверки работы "{homework_name}". '
            f'{verdict}')


def main():
    """Основная логика работы бота."""
    if not check_tokens():
        raise SystemExit('Не заданы переменные окружения, бот остановлен')
    bot = telegram.Bot(token=TELEGRAM_TOKEN)
    send_message(bot, 'Бот запущен')
    timestamp = int(time.time())
    prev_message = ''
    while True:
        try:
            response = get_api_answer(timestamp)
            timestamp = response.get('current_date', int(time.time()))
            homeworks = check_response(response)
            if homeworks:
                message = parse_status(homeworks[0])
                if message != prev_message:
                    send_message(bot, message)
                    prev_message = message
            else:
                logger.info('Ничего нового не произошло')
        except Exception as error:
            error_message = f'Сбой в работе программы: {error}'
            logger.error(error_message, exc_info=True)
            if error_message != prev_message:
                send_message(bot, error_message)
                prev_message = error_message
        time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    main()
