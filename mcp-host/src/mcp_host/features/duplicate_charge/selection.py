"""Interpretar los datos de la compra sin aceptar identificadores del chat."""
import re
from dataclasses import dataclass

from mcp_host.features.duplicate_charge.schemas import Transaction

_DATE = re.compile(r"\b(?:(\d{4}-\d{2}-\d{2})|(\d{1,2})/(\d{1,2})/(\d{4}))\b")
_PRICE = re.compile(
    r"(?<![\w.,/-])(?:(?:por|de|veces)\s+)?(s/\.?|pen|usd)?\s*"
    r"(\d+)(?:[.,](\d+))?(?:\s*(soles|pen|usd)\b)?(?!\w)",
)
_ACCENTS = str.maketrans("áéíóúü", "aeiouu")


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold().translate(_ACCENTS)))


def _merchant(text: str, clarifying: bool) -> set[str]:
    if clarifying:
        return _words(text) - {"el", "del", "de", "por", "en", "fue"}
    place = re.search(r"\ben\s+(?!tarjeta\b)([a-záéíóúñü].*)", text)
    if not place:
        return set()
    return _words(place[1]) - {"el", "del", "por"}


@dataclass(frozen=True, repr=False)
class PurchaseDescription:
    dates: set[str]
    amounts: set[str]
    currencies: set[str]
    merchant: set[str]

    def matches(self, original: Transaction, charge: Transaction) -> bool:
        return (
            self.dates <= {original.posted_at[:10], charge.posted_at[:10]}
            and self.amounts <= {charge.amount.removeprefix("-")}
            and self.currencies <= {charge.currency}
            and self.merchant <= _words(charge.merchant_name)
        )


def describe(text: str, *, clarifying: bool) -> PurchaseDescription | None:
    dates = {
        iso or f"{year}-{month.zfill(2)}-{day.zfill(2)}"
        for iso, day, month, year in _DATE.findall(text)
    }
    rest = _DATE.sub(" ", text.casefold()).strip()
    amounts, currencies = set(), set()
    for price in _PRICE.finditer(rest):
        prefix, major, minor, suffix = price.groups("")
        # Fuera de una aclaración, un número suelto puede ser parte de la tarjeta.
        if not clarifying and price[0].strip() == major and rest != major:
            continue
        amounts.add(f"{major}.{minor.ljust(2, '0')}")
        currencies.update("USD" if unit == "usd" else "PEN" for unit in (prefix, suffix) if unit)
    merchant = _merchant(_PRICE.sub(" ", rest), clarifying)
    if clarifying and not (dates or amounts or merchant):
        return None
    return PurchaseDescription(dates, amounts, currencies, merchant)
