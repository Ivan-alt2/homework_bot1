import asyncio
import logging
import os
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    logging.critical("Ошибка: Переменная окружения BOT_TOKEN не найдена!")
    exit(1)


async def cmd_start(message: types.Message):
    """Обработчик команды /start."""
    await message.answer("Привет! Я бот-помощник.")


async def echo_handler(message: types.Message):
    """Обработчик текстовых сообщений (эхо)."""
    await message.answer(f"Эхо: {message.text}")


async def main():
    """
    Точка входа в приложение.
    Создает бота, регистрирует обработчики и запускает polling.
    """
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()

    # Регистрация хендлеров через декораторы
    @dp.message(CommandStart())
    async def _cmd_start(message: types.Message):
        await cmd_start(message)

    @dp.message(F.text)
    async def _echo_handler(message: types.Message):
        await echo_handler(message)

    logging.info("Бот запущен...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
