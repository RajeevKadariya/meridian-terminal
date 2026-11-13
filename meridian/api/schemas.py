"""Request/response schemas for the REST API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class PortfolioCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    currency: str = Field(default="USD", min_length=3, max_length=3)

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, value: str) -> str:
        return value.upper()


class TransactionCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=12)
    side: Literal["BUY", "SELL", "DIVIDEND"]
    quantity: float = Field(gt=0)
    price: float = Field(ge=0)
    fees: float = Field(default=0, ge=0)
    trade_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str | None = Field(default=None, max_length=500)

    @field_validator("symbol")
    @classmethod
    def upper_symbol(cls, value: str) -> str:
        return value.upper()


class WatchlistCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class WatchlistItemCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=12)
    note: str | None = Field(default=None, max_length=300)

    @field_validator("symbol")
    @classmethod
    def upper_symbol(cls, value: str) -> str:
        return value.upper()


class AlertCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=12)
    kind: Literal["price", "change_percent", "volume"]
    threshold: float
    direction: Literal["above", "below"] = "above"
    note: str | None = Field(default=None, max_length=300)

    @field_validator("symbol")
    @classmethod
    def upper_symbol(cls, value: str) -> str:
        return value.upper()


class SavedScreenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    criteria: dict


class ErrorResponse(BaseModel):
    error: str
    detail: str | None = None
    provider: str | None = None
