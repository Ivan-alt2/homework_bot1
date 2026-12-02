# Telegram Echo Bot (Деплой)

Бот для проверки статуса домашней работы. 
Подготовлен для деплоя на PythonAnywhere.

## Запуск локально

1. Создайте файл `.env` из `.env.example` и впишите токен.
2. Установите зависимости:
   `pip install -r requirements.txt`
3. Запустите:
   `python homework.py`

## Деплой на PythonAnywhere

1. Загрузите `homework.py` и `requirements.txt` во вкладку **Files**.
2. В **Consoles** (Bash) выполните:
   `python3.10 -m venv venv`
   `source venv/bin/activate`
   `pip install -r requirements.txt`
3. **Бесплатный тариф (Web):**
   * Создайте Web App (Flask).
   * В WSGI замените код на импорт `handle_webhook`.
   * Установите вебхук через консоль.
4. **Платный тариф (Always-on):**
   * Во вкладке Tasks добавьте задачу:
     `source /home/логин/venv/bin/activate && python /home/логин/homework.py`
