"""Public API for Rental and Run. No web or database dependencies."""

import os

from .domain import Earnings, Entry, LedgerConflict, RentalSnapshot, validate_fee_bps
from .repository import LedgerRepository, MemoryRepository
from .service import Ledger, on_run_state

__all__ = [
    "Earnings",
    "Entry",
    "Ledger",
    "LedgerConflict",
    "LedgerRepository",
    "MemoryRepository",
    "RentalSnapshot",
    "configured_fee_bps",
    "on_run_state",
]


def configured_fee_bps() -> int:
    """Rental calls this once at rental creation. Never reprice an existing run."""
    return validate_fee_bps(int(os.getenv("AGENTHUB_FEE_BPS", "1500")))
