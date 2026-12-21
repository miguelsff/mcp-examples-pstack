from dataclasses import dataclass, field
from typing import Literal

from mcp_host.features.duplicate_charge.review import PendingSelection, Review
from mcp_host.features.duplicate_charge.schemas import ClaimStatus, PublicMessage, PublicResult, Receipt

Status = ClaimStatus | Literal[
    "no_candidates", "needs_purchase_details", "proposed", "declined", "expired", "registering",
    "registration_unknown", "summarized", "examples", "read_complete",
]


def price(amount: str, currency: str) -> str:
    return f"{'S/' if currency == 'PEN' else currency} {amount}"


@dataclass
class ClaimResult:
    receipt: Receipt | None = None
    notification_status: Literal["sent", "failed", "outcome_unknown"] | None = None


@dataclass
class Case:
    owner: str
    status: Status
    review: Review | None = None
    pending: PendingSelection | None = None
    proposal_id: str | None = None
    expires_at: float = 0
    claim_id: str | None = None
    deferred: bool = False
    follow_up: bool = False
    confirmation: Literal["in_flight", "outcome_unknown", "stale"] | None = None
    result: ClaimResult = field(default_factory=ClaimResult)

    @property
    def can_confirm(self) -> bool:
        return (
            self.status == "awaiting_confirmation" and self.result.receipt is None
            and self.review is not None and self.review.evidence.verdict == "confirmed"
            and self.claim_id is not None and self.confirmation is None
        )

    def message(self) -> str:
        if self.status == "summarized" and self.review:
            return self.review.report.message()
        if self.status == "proposed" and self.review:
            review = self.review
            return (
                f"{review.report.message()} ¿Quieres registrar un reclamo por el segundo cargo "
                f"en {review.charge.merchant_name} con tu tarjeta {review.card}?"
            )
        if self.result.receipt:
            cost = price(self.result.receipt.amount, self.result.receipt.currency)
            return f"Registramos el extorno de {cost}. Tu constancia es {self.result.receipt.reversal_id}."
        if self.confirmation in ("in_flight", "outcome_unknown"):
            return f"Estamos verificando el resultado de tu reclamo {self.claim_id}."
        if self.confirmation == "stale":
            return f"El asesor debe volver a verificar el estado de tu reclamo {self.claim_id}."
        if self.can_confirm and (self.follow_up or self.deferred):
            return (
                f"Tu reclamo {self.claim_id} está registrado. "
                "Solo el asesor puede confirmar el extorno desde su panel."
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
            "pending_review": f"Tu reclamo {self.claim_id} queda pendiente de revisión.",
            "resolved_no_duplicate": f"El reclamo {self.claim_id} se cerró. Son compras distintas.",
            "reversed": f"El banco ya registró el extorno del reclamo {self.claim_id}.",
        }[self.status]

    def public(self, conversation_id: str) -> dict:
        result = None
        if self.claim_id:
            receipt = self.result.receipt.model_dump() if self.result.receipt else {}
            result = PublicResult(claim_id=self.claim_id, **receipt)
        return PublicMessage(
            conversation_id=conversation_id, message=self.message(), result=result,
            proposal_id=self.proposal_id if self.status == "proposed" else None,
        ).model_dump(exclude_none=True)

    def panel(self, conversation_id: str) -> dict:
        # El panel histórico del asesor aún usa el nombre de la primera aclaración.
        status = "needs_amount" if self.status == "needs_purchase_details" else self.status
        return {
            "conversation_id": conversation_id,
            "status": "reversed" if self.result.receipt else status,
            "claim_id": self.claim_id,
            "can_confirm": self.can_confirm and self.owner == conversation_id,
            "deferred": self.deferred and self.result.receipt is None,
            "confirmation": None if self.result.receipt else self.confirmation,
            "outcome_unknown": self.result.receipt is None and (
                self.confirmation == "outcome_unknown" or self.status == "registration_unknown"
            ),
            "notification_status": self.result.notification_status,
            "reversal_id": self.result.receipt.reversal_id if self.result.receipt else None,
            "public": self.public(conversation_id),
            **(self.review.panel() if self.review else {}),
        }
