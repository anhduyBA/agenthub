"""Storage seam for the future M4 SQL tables. See README for transaction rules."""

from collections import Counter
from threading import Lock
from typing import Protocol
from uuid import UUID

from .domain import Entry


class LedgerRepository(Protocol):
    def append_once(self, entry: Entry) -> Entry:
        """Atomically insert or return the existing winner for this run and phase.

        SQL: unique hold per run, unique settlement shared by capture and release.
        Persist snapshot and all postings in the same transaction. Never overwrite.
        """
        ...

    def journal(self, run_id: UUID) -> tuple[Entry, ...]:
        """Return hold first, then settlement if present."""
        ...

    def entries(self) -> tuple[Entry, ...]:
        """Consistent read for balances."""
        ...

    def captured(self, developer_user_id: UUID) -> list[tuple[str, str, int]]:
        """(currency, account, total) over the captures of one developer's agents."""
        ...


class MemoryRepository:
    """One process only. Multiple Ledger instances can share the same repository."""

    def __init__(self):
        self._runs: dict[UUID, tuple[Entry, ...]] = {}
        self._lock = Lock()

    def append_once(self, entry: Entry) -> Entry:
        with self._lock:
            journal = self._runs.get(entry.run_id, ())
            index = 0 if entry.kind == "hold" else 1
            if len(journal) > index:
                return journal[index]
            if len(journal) != index or (journal and journal[0].rental != entry.rental):
                raise ValueError("Settlement requires a matching hold")
            self._runs[entry.run_id] = (*journal, entry)
            return entry

    def journal(self, run_id: UUID) -> tuple[Entry, ...]:
        with self._lock:
            return self._runs.get(run_id, ())

    def entries(self) -> tuple[Entry, ...]:
        with self._lock:
            return tuple(entry for journal in self._runs.values() for entry in journal)

    def captured(self, developer_user_id: UUID) -> list[tuple[str, str, int]]:
        totals = Counter()
        for entry in self.entries():
            if (
                entry.kind == "capture"
                and entry.rental.developer_user_id == developer_user_id
            ):
                for posting in entry.postings:
                    key = entry.rental.currency, posting.account
                    totals[key] += posting.amount_minor
        return [(*key, total) for key, total in totals.items()]
