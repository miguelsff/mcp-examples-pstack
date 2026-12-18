"""Errores de dominio del servicio bancario.

Excepciones puras de dominio, sin dependencias de frameworks ni de las
capas de aplicación o infraestructura.
"""

from __future__ import annotations


class DomainError(Exception):
    """Error base para todas las excepciones del dominio."""


class NotFoundError(DomainError):
    """Un recurso del dominio (cuenta, tarjeta, movimiento, etc.) no existe."""


class AccountNotFoundError(NotFoundError):
    """No se encontró la cuenta solicitada."""

    def __init__(self, account_id: str) -> None:
        super().__init__(f"No se encontró la cuenta '{account_id}'")
        self.account_id = account_id


class CardNotFoundError(NotFoundError):
    """No se encontró la tarjeta solicitada."""

    def __init__(self, card_id: str) -> None:
        super().__init__(f"No se encontró la tarjeta '{card_id}'")
        self.card_id = card_id


class InvalidOperationError(DomainError):
    """La operación solicitada no es válida para el recurso dado."""


class InsufficientFundsError(InvalidOperationError):
    """La cuenta no cuenta con saldo suficiente para la operación."""

    def __init__(self, account_id: str) -> None:
        super().__init__(f"Saldo insuficiente en la cuenta '{account_id}'")
        self.account_id = account_id


class InputValidationError(InvalidOperationError, ValueError):
    """Argumentos inválidos; distinguibles de un ValueError inesperado del código."""


class CardNotActiveError(InvalidOperationError):
    """La tarjeta no está activa y no puede operar."""

    def __init__(self, card_id: str) -> None:
        super().__init__(f"La tarjeta '{card_id}' no está activa")
        self.card_id = card_id


class InvalidInstallmentPlanError(InvalidOperationError):
    """El plan de cuotas solicitado no es válido para la operación."""


class ExternalServiceError(DomainError):
    """Error al comunicarse con un servicio externo (API, LLM, etc.)."""

    def __init__(self, service: str, detail: str | None = None) -> None:
        message = f"Error en el servicio externo '{service}'"
        if detail:
            message = f"{message}: {detail}"
        super().__init__(message)
        self.service = service
        self.detail = detail


class ExternalTimeoutError(ExternalServiceError):
    """El proveedor no respondió dentro del tiempo permitido."""


class InvalidExternalResponseError(ExternalServiceError):
    """El proveedor devolvió JSON o datos que incumplen su contrato."""
