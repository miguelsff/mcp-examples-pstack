"""Interpretar los datos de la compra sin aceptar identificadores del chat."""
import re
from dataclasses import dataclass

from mcp_host.features.duplicate_charge.schemas import Transaction

_DATE = re.compile(r"\b(?:(\d{4}-\d{2}-\d{2})|(\d{1,2})/(\d{1,2})/(\d{4}))\b")
_PRICE = re.compile(
    r"(?<![\w.,/-])(?:(?:por|de|veces|y)\s+)?(s/\.?|pen|usd|(?:us)?\$)?\s*"
    r"(\d+)(?:[.,](\d+))?(?:\s*(soles|pen|usd|d[oó]lar(?:es)?|(?:us)?\$))?(?!\w)",
)
_ACCENTS = str.maketrans("áéíóúü", "aeiouu")
_CARD = re.compile(r"\b(?:con\s+)?tarjeta\s+terminada\s+en\s+(\d{4})\b")
# El Server solo entrega identificadores opacos. Las terminaciones son de la demo local.
_ENDINGS = {"CARD-0001": "4521", "CARD-0002": "6184"}


def masked_card(charge: Transaction) -> str:
    ending = _ENDINGS.get(charge.card_id)
    return f"•••• {ending}" if ending else "••••"


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold().translate(_ACCENTS)))


def _merchant(text: str, clarifying: bool) -> set[str]:
    if clarifying:
        return _words(text) - {"el", "del", "de", "por", "en", "fue"}
    merchant = set()
    if subject := re.match(r"^([^.,;!?]+?)\s+me\s+cobr[oó]\b", text):
        merchant.update(_words(subject[1]))
    elif text.startswith(("tienda ", "comercio ")):
        merchant.update(_words(text))
    if place := re.search(r"\b(?:en\s+|comercio:\s*)(\S.*)", text, re.DOTALL):
        merchant.update(_words(place[1]) - {"el", "del", "por"})
    return merchant


@dataclass(frozen=True, repr=False)
class PurchaseDescription:
    dates: set[str]
    amounts: set[str]
    currencies: set[str]
    merchant: set[str]
    endings: set[str]

    def matches(self, original: Transaction, charge: Transaction) -> bool:
        return (
            self.dates <= {original.posted_at[:10], charge.posted_at[:10]}
            and self.amounts <= {charge.amount.removeprefix("-")}
            and self.currencies <= {charge.currency}
            and self.merchant <= _words(charge.merchant_name)
            and self.endings <= {_ENDINGS.get(charge.card_id, "")}
        )


def describe(text: str, *, clarifying: bool) -> PurchaseDescription | None:
    if _words(text) & {"no", "ni", "tampoco", "excepto", "o", "u"}:
        return None
    dates = {
        iso or f"{year}-{month.zfill(2)}-{day.zfill(2)}"
        for iso, day, month, year in _DATE.findall(text)
    }
    rest = _DATE.sub(" ", text.casefold()).strip()
    endings = set(_CARD.findall(rest))
    rest = _CARD.sub(" ", rest).strip()
    amounts, currencies = set(), set()

    def read_price(price: re.Match[str]) -> str:
        prefix, major, minor, suffix = price.groups("")
        # En «Tienda 24 por S/ 35», solo el segundo número es un importe.
        if price[0].strip() == major and rest != major:
            return price[0]
        amounts.add(f"{major}.{minor.ljust(2, '0')}")
        currencies.update("PEN" if unit in {"pen", "soles", "s/", "s/."} else "USD"
                          for unit in (prefix, suffix) if unit)
        return " "

    merchant = _merchant(_PRICE.sub(read_price, rest), clarifying)
    if clarifying and not (dates or amounts or merchant or endings):
        return None
    return PurchaseDescription(dates, amounts, currencies, merchant, endings)
