"""Бот присылает в Telegram уведомления о смене статуса домашки в Практикуме."""

import logging
import os
import sys
import time
from http import HTTPStatus
from logging.handlers import RotatingFileHandler

import requests
import telebot
from dotenv import load_dotenv

import exceptions

load_dotenv()

PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

REQUEST_URL = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
AUTH_HEADER = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}
REQUEST_TIMEOUT = 10
POLL_INTERVAL = 600  # пауза между опросами API, секунд

VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.',
}

LOG_FORMAT = '%(asctime)s - %(levelname)s - %(funcName)s - %(message)s'


def setup_logging():
    """Выводит логи в консоль и дублирует их в ротирующийся файл."""
    logging.basicConfig(
        level=logging.DEBUG,
        format=LOG_FORMAT,
        handlers=[
            logging.StreamHandler(sys.stdout),
            RotatingFileHandler(
                'program.log',
                mode='w',
                maxBytes=5_000_000,
                backupCount=5,
                encoding='utf-8',
            ),
        ],
    )


def is_environment_ready():
    """Возвращает True, если все обязательные переменные окружения заданы."""
    required = {
        'PRACTICUM_TOKEN': PRACTICUM_TOKEN,
        'TELEGRAM_TOKEN': TELEGRAM_TOKEN,
        'TELEGRAM_CHAT_ID': TELEGRAM_CHAT_ID,
    }
    absent = [
        key
        for key, value in required.items()
        if value is None or not str(value).strip()
    ]
    if absent:
        logging.critical(
            'Не заданы переменные окружения: %s. Работа остановлена.',
            ', '.join(absent),
        )
    return not absent


def fetch_statuses(checkpoint):
    """Запрашивает у API домашки, изменившиеся после момента checkpoint."""
    try:
        api_response = requests.get(
            REQUEST_URL,
            headers=AUTH_HEADER,
            params={'from_date': checkpoint},
            timeout=REQUEST_TIMEOUT,
        )
    except requests.RequestException as error:
        raise exceptions.RequestError(
            f'Не удалось соединиться с {REQUEST_URL}: {error}'
        ) from error

    if api_response.status_code != HTTPStatus.OK:
        raise exceptions.RequestError(
            f'API вернул неожиданный статус: {api_response.status_code}'
        )

    try:
        return api_response.json()
    except ValueError as error:
        raise exceptions.RequestError(
            f'Ответ API не удалось разобрать как JSON: {error}'
        ) from error


def extract_homeworks(payload):
    """Достаёт из ответа API список работ и проверяет его структуру."""
    if not isinstance(payload, dict):
        raise TypeError('Ожидался словарь в ответе API, получено другое.')

    if 'homeworks' not in payload:
        raise KeyError('В ответе API нет ключа homeworks.')

    if not isinstance(payload['homeworks'], list):
        raise TypeError('Значение homeworks должно быть списком.')

    return payload['homeworks']


def describe_homework(homework):
    """Формирует текст уведомления по одной работе."""
    for field in ('homework_name', 'status'):
        if field not in homework:
            raise KeyError(f'В карточке работы нет ключа {field}.')

    title, state = homework['homework_name'], homework['status']
    if state not in VERDICTS:
        raise ValueError(f'Неизвестный статус работы: {state}')

    return f'"{title}": {VERDICTS[state]}'


def push_message(bot, text):
    """Пытается отправить сообщение и сообщает, удалась ли попытка."""
    try:
        bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=text)
    except exceptions.BotError as error:
        logging.error('Telegram не принял сообщение: %s', error)
        return False
    logging.debug('Уведомление доставлено: %s', text)
    return True


def run_polling(bot):
    """Бесконечный цикл: опрос API, разбор статусов, отправка уведомлений."""
    checkpoint = int(time.time())
    last_sent = ''

    while True:
        try:
            payload = fetch_statuses(checkpoint)
            homeworks = extract_homeworks(payload)

            if not homeworks:
                logging.debug('Новых статусов пока нет.')
            else:
                push_message(bot, describe_homework(homeworks[0]))

            checkpoint = payload.get('current_date', checkpoint)
            last_sent = ''

        except exceptions.BotError as error:
            logging.error('Ошибка обращения к API: %s', error)
        except (TypeError, KeyError, ValueError) as error:
            logging.error('Некорректные данные от API: %s', error)
        except Exception as error:  # страховка от непредвиденного сбоя
            logging.exception('Незапланированная ошибка: %s', error)
        else:
            continue

        alert = f'Сбой в работе программы: {error}'
        if alert != last_sent and push_message(bot, alert):
            last_sent = alert

        time.sleep(POLL_INTERVAL)


def main():
    """Точка входа: проверка окружения, запуск бота и цикла опроса."""
    if not is_environment_ready():
        sys.exit('Завершение: отсутствуют обязательные переменные окружения.')

    setup_logging()
    logging.info('Бот запущен, интервал опроса — %s секунд.', POLL_INTERVAL)

    bot = telebot.TeleBot(token=TELEGRAM_TOKEN, parse_mode=None)
    run_polling(bot)


if __name__ == '__main__':
    main()
