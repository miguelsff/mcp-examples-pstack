from dataclasses import dataclass
from typing import Literal

from mcp_host.features.duplicate_charge.review import PendingSelection, Review
from mcp_host.features.duplicate_charge.schemas import ClaimStatus, PublicMessage, PublicResult

Status = ClaimStatus | Literal[
    "no_candidates", "needs_purchase_details", "proposed", "declined", "expired", "registering",
    "registration_unknown", "summarized", "examples", "read_complete",
]


@dataclass
class Case:
    status: Status
    review: Review | None = None
    pending: PendingSelection | None = None
    proposal_id: str | None = None
    expires_at: float = 0
    claim_id: str | None = None

    def message(self) -> str:
        if self.status == "summarized" and self.review:
            return self.review.report.message()
        if self.status == "proposed" and self.review:
            review = self.review
            return (
                f"{review.report.message()} ¿Quieres registrar un reclamo por el segundo cargo "
                f"en {review.charge.merchant_name} con tu tarjeta {review.card}?"
            )
        return {
            "examples": "Estoy en modo simulado. Elige uno de los ejemplos disponibles para empezar.",
            "read_complete": "La consulta se completó correctamente.",
            "no_candidates": "No encontré dos cargos coincidentes.",
            "needs_purchase_details": "¿Puedes indicar el comercio, la fecha o el importe de tu compra?",
            "declined": "No registramos el reclamo.",
            "expired": "La propuesta venció. Solicita otra revisión de los cargos.",
            "registering": "Estamos registrando tu reclamo.",
            "registration_unknown": "No pudimos confirmar si el banco registró tu reclamo.",
            "awaiting_confirmation": f"Registramos tu reclamo {self.claim_id}. Sigue en revisión.",
        }[self.status]

    def public(self, conversation_id: str) -> dict:
        result = PublicResult(claim_id=self.claim_id) if self.claim_id else None
        return PublicMessage(
            conversation_id=conversation_id, message=self.message(), result=result,
            proposal_id=self.proposal_id if self.status == "proposed" else None,
        ).model_dump(exclude_none=True)
