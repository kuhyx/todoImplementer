"""List prices per token class, for pricing input / writes / reads / output.

The store keeps one ``usd`` per call, not per class, so the token-class and
output panels price each class themselves, with the table and the lookup that
computed ``turns.usd`` (``tokens/prices.py``). Turns with no 1h/5m split are
priced as 5m writes, as there.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from todoimpl.tokens import prices


@dataclass(frozen=True)
class Price:
    """USD per million tokens of each class, for one model."""

    input: float
    output: float
    cache_read: float
    write_5m: float
    write_1h: float

    def usd(self, tokens: float, per_mtok: float) -> float:
        """``tokens`` at ``per_mtok`` dollars per million."""
        return tokens * per_mtok / prices.PER_MILLION


@dataclass(frozen=True)
class PriceBook:
    """The ingest's price book, with the price of a cache write."""

    book: prices.PriceBook
    source: str

    def price(self, model: str) -> Price:
        """What the ingest prices ``model`` at."""
        found = self.book.for_model(model)
        return Price(
            input=found.input,
            output=found.output,
            cache_read=found.cache_read,
            write_5m=found.input * prices.WRITE_5M,
            write_1h=found.input * prices.WRITE_1H,
        )


BOOK = PriceBook(
    prices.PRICES,
    str(json.loads(prices.PRICES_PATH.read_text(encoding="utf-8"))["_source"]),
)
