"""Trade data model shared by every module: legs (futures / options on futures) and trades."""
from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from energylab.contracts import future_expiry, get_product, option_expiry, parse_contract

LegKind = Literal["future", "call", "put"]


class Leg(BaseModel):
    """One leg. `quantity` is signed lots (+ long, - short). Price units follow the product quote unit."""

    kind: LegKind
    contract: str = Field(description="Underlying futures contract code, e.g. 'CLH27'")
    quantity: float = Field(description="Signed number of lots (+long / -short)")
    strike: float | None = Field(default=None, description="Option strike in quote units; None for futures")
    entry_price: float | None = Field(default=None, description="Optional traded price (premium or futures price)")
    vol: float | None = Field(default=None, description="Optional user-supplied implied vol (decimal), overrides surface")

    @field_validator("contract")
    @classmethod
    def _valid_contract(cls, v: str) -> str:
        v = v.upper().strip()
        try:
            sym, _, _ = parse_contract(v)
            get_product(sym)
        except (KeyError, ValueError, IndexError) as e:
            raise ValueError(f"invalid contract code {v!r}: {e}") from e
        return v

    @model_validator(mode="after")
    def _strike_rules(self) -> Leg:
        if self.kind == "future" and self.strike is not None:
            raise ValueError("futures legs take no strike")
        if self.kind != "future" and (self.strike is None):
            raise ValueError("option legs need a strike")
        if self.quantity == 0:
            raise ValueError("quantity must be non-zero")
        return self

    @property
    def symbol(self) -> str:
        return parse_contract(self.contract)[0]

    @property
    def delivery(self) -> tuple[int, int]:
        _, y, m = parse_contract(self.contract)
        return y, m

    @property
    def multiplier(self) -> float:
        return get_product(self.symbol).multiplier

    @property
    def expiry(self) -> dt.date:
        y, m = self.delivery
        return future_expiry(self.symbol, y, m) if self.kind == "future" else option_expiry(self.symbol, y, m)

    def label(self) -> str:
        side = "+" if self.quantity > 0 else ""
        if self.kind == "future":
            return f"{side}{self.quantity:g} {self.contract} fut"
        return f"{side}{self.quantity:g} {self.contract} {self.strike:g} {self.kind[0].upper()}"


class Trade(BaseModel):
    name: str = "unnamed trade"
    legs: list[Leg] = Field(min_length=1)
    thesis: str | None = None

    @property
    def symbols(self) -> list[str]:
        return sorted({leg.symbol for leg in self.legs})

    @property
    def contracts(self) -> list[str]:
        return sorted({leg.contract for leg in self.legs})

    @property
    def last_expiry(self) -> dt.date:
        return max(leg.expiry for leg in self.legs)

    @property
    def first_expiry(self) -> dt.date:
        return min(leg.expiry for leg in self.legs)

    def describe(self) -> str:
        return f"{self.name}: " + ", ".join(leg.label() for leg in self.legs)


class MarketSnapshot(BaseModel):
    """Everything needed to value a trade at one instant.

    forwards: contract code -> futures price.
    vols: contract code -> ATM vol (decimal); smile handled by a VolSurface when supplied.
    """

    asof: dt.date
    forwards: dict[str, float]
    atm_vols: dict[str, float] = Field(default_factory=dict)
    rate: float = 0.04
    source: str = "unknown"
    notes: list[str] = Field(default_factory=list)
