"""Simulated settlement. Only trusted control-plane code supplies IDs and terms."""

import re
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

Account = Literal["payer", "reserved", "developer", "platform"]
Operation = Literal["hold", "capture", "release"]


class LedgerConflict(ValueError):
    """Missing hold, changed retry, or incompatible terminal outcome."""


def validate_fee_bps(value: int) -> int:
    if type(value) is not int or not 0 <= value <= 10_000:
        raise ValueError("fee_bps must be an integer in 0..10000")
    return value


@dataclass(frozen=True)
class RentalSnapshot:
    rental_id: UUID
    renter_user_id: UUID
    developer_user_id: UUID
    currency: str
    amount_minor: int
    fee_bps: int

    def __post_init__(self):
        for value in (self.rental_id, self.renter_user_id, self.developer_user_id):
            if not isinstance(value, UUID):
                raise ValueError("Expected UUID for rental and user IDs")
        if not isinstance(self.currency, str) or not re.fullmatch(
            "[A-Z]{3}", self.currency
        ):
            raise ValueError("Invalid currency")
        if (
            type(self.amount_minor) is not int
            or not 1 <= self.amount_minor <= 2**53 - 1
        ):
            raise ValueError("Invalid amountMinor")
        validate_fee_bps(self.fee_bps)

    @classmethod
    def from_rental(
        cls, rental: dict, *, renter_user_id: UUID, developer_user_id: UUID
    ):
        """Project an already validated OpenAPI Rental plus server-side ownership."""
        return cls(
            UUID(str(rental["rental_id"])),
            renter_user_id,
            developer_user_id,
            rental["price"]["currency"],
            rental["price"]["amountMinor"],
            rental["fee_bps"],
        )


@dataclass(frozen=True)
class Posting:
    account: Account
    side: Literal["debit", "credit"]
    amount_minor: int

    def __post_init__(self):
        if type(self.amount_minor) is not int or self.amount_minor < 1:
            raise ValueError("Postings must use positive integer minor units")
        if self.side not in ("debit", "credit"):
            raise ValueError("Invalid posting side")

    @property
    def signed(self) -> int:
        return self.amount_minor if self.side == "credit" else -self.amount_minor


@dataclass(frozen=True)
class Entry:
    run_id: UUID
    rental: RentalSnapshot
    kind: Operation
    postings: tuple[Posting, ...]
    reason: str | None = None

    def __post_init__(self):
        if not isinstance(self.run_id, UUID):
            raise ValueError("Expected UUID for run_id")
        if len(self.postings) < 2 or sum(p.signed for p in self.postings) != 0:
            raise ValueError("Unbalanced journal entry")


@dataclass(frozen=True)
class Earnings:
    currency: str
    gross_minor: int
    platform_fee_minor: int
    developer_share_minor: int
    provider_fee_minor: int = 0
