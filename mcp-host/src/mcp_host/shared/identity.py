from dataclasses import dataclass


@dataclass(frozen=True, repr=False)
class Identity:
    advisor_id: str
    attention_id: str
    bearer: str
    expires_at: float
