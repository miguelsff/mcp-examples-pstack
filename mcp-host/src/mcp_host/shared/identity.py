from dataclasses import dataclass


@dataclass(frozen=True, repr=False)
class Identity:
    subject: str
    attention_id: str
    bearer: str
    expires_at: float
    sid: str | None = None
    advisor: bool = False
