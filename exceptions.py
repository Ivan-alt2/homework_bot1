"""Исключения бота проверки домашки Яндекс Практикума."""


class PracticumAPIError(Exception):
    """Ошибка при работе с API Практикума."""

    def __init__(self, message, endpoint=None, status_code=None):
        super().__init__(message)
        self.endpoint = endpoint
        self.status_code = status_code


class DataStructureError(Exception):
    """Ошибка структуры ответа API."""


class UnknownStatusError(Exception):
    """Неизвестный статус домашней работы."""

    def __init__(self, message, received_status=None):
        super().__init__(message)
        self.received_status = received_status
