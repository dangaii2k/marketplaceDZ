class DomainError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


class NotFound(DomainError):
    def __init__(self, entity):
        super().__init__(404, "not_found", f"{entity} не найден(а)")


class Unauthorized(DomainError):
    def __init__(self):
        super().__init__(401, "unauthorized", "Проверьте учётные данные или токен")


class InsufficientStock(DomainError):
    def __init__(self, pid, stock):
        super().__init__(
            409, "insufficient_stock", f"Товар {pid}, доступно {stock} шт."
        )
