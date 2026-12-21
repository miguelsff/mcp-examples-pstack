from pathlib import Path

import httpx

from .features.context import DemoCall
from .features.create_claim.tool import create_claim
from .features.detect_duplicates.tool import detect_duplicates
from .features.get_transactions.tool import get_transactions
from .features.notify_customer.tool import notify_customer
from .features.reverse_transaction.tool import reverse_transaction
from .features.schema import schema
from .features.security import load_credentials
from .features.settings import DemoSettings as Settings
from .features.summarize_case.tool import summarize_case
from .features.verify_payment.tool import verify_payment
from .shared.llm.factory import select_provider
from .shared.tool import Catalog

__all__ = ["Settings", "build_catalog", "load_credentials"]


def build_catalog(settings: Settings, http: httpx.AsyncClient) -> Catalog:
    prompt = Path(__file__).parent / "features/summarize_case/prompt.md"
    text = prompt.read_text(encoding="utf-8")
    try:
        provider = select_provider(settings.llm, http, text)
    except ValueError as exc:
        raise ValueError(f"summarize_case: {exc}") from None
    tools = [
        get_transactions, detect_duplicates(settings.fraud.duplicate_window_seconds),
        verify_payment, summarize_case,
        create_claim, reverse_transaction, notify_customer,
    ]
    return Catalog(
        tools, name="Fraude", context=lambda name, cas: DemoCall(name, cas, settings, provider), schema=schema,
    )
