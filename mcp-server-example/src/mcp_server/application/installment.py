"""Caso de uso local (sin I/O) para calcular una cuota de crédito."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, DecimalException

from mcp_server.domain.errors import InvalidInstallmentPlanError

TWO_PLACES = Decimal("0.01")


def calculate_installment(capital: Decimal, tasa: Decimal, plazo: int) -> Decimal:
    """Calcula la cuota fija (sistema francés) para un capital, tasa por periodo y plazo dados."""
    if not capital.is_finite() or not tasa.is_finite():
        raise InvalidInstallmentPlanError("capital y tasa deben ser finitos")
    if isinstance(plazo, bool) or not isinstance(plazo, int):
        raise InvalidInstallmentPlanError("plazo debe ser un entero")
    if capital <= 0:
        raise InvalidInstallmentPlanError("capital debe ser mayor a cero")
    if tasa < 0:
        raise InvalidInstallmentPlanError("tasa no puede ser negativa")
    if plazo < 1:
        raise InvalidInstallmentPlanError("plazo debe ser al menos 1")

    try:
        if tasa == 0:
            cuota = capital / plazo
        else:
            factor = (1 + tasa) ** plazo
            cuota = capital * tasa * factor / (factor - 1)
        return cuota.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except DecimalException as exc:
        raise InvalidInstallmentPlanError(
            "el cálculo excede la precisión admitida"
        ) from exc
