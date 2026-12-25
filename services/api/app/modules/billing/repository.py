"""`LedgerRepository` của Duy trên bảng billing.*: sổ cái không mất khi khởi động lại.

Chạy trong transaction của người gọi và không tự commit: Run API ghi trạng thái run và
bút toán rồi commit một lần (docs/run-protocol-v1.md). Điều khoản tiền không lưu lại ở
đây mà suy ra qua run -> rental -> agent, bằng cửa công khai của từng module.
"""

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..ledger import Entry, RentalSnapshot
from ..ledger.domain import Posting
from ..rental.access import rental_terms, rentals_sold_by
from ..run.access import rentals_of_runs, runs_of
from .models import LedgerEntry, LedgerTransaction

SETTLEMENTS = ("capture", "release")


class SqlRepository:
    def __init__(self, db: Session):
        self._db = db

    def append_once(self, entry: Entry) -> Entry:
        winner = self._slot(entry.run_id, entry.kind)
        if winner is not None:
            # Gửi lại: trả bút toán đã ghi; Ledger tự báo LedgerConflict nếu khác.
            return winner
        if entry.kind != "hold" and self._slot(entry.run_id, "hold") is None:
            raise ValueError("Settlement requires a matching hold")
        if self._terms([entry.run_id]).get(entry.run_id) != entry.rental:
            raise ValueError("Terms must match the run's rental")
        try:
            # Savepoint: lỗi trùng chỉ huỷ phần này, không huỷ transaction của người gọi.
            with self._db.begin_nested():
                self._insert(entry)
        except IntegrityError:
            # Request song song đã ghi trước (index unique theo run): trả bút toán thắng.
            winner = self._slot(entry.run_id, entry.kind)
            if winner is None:
                raise
            return winner
        return entry

    def journal(self, run_id: UUID) -> tuple[Entry, ...]:
        return self._load(
            select(LedgerTransaction)
            .where(LedgerTransaction.run_id == run_id)
            .order_by(LedgerTransaction.kind != "hold")
        )

    def entries(self) -> tuple[Entry, ...]:
        return self._load(
            select(LedgerTransaction).order_by(
                LedgerTransaction.created_at, LedgerTransaction.id
            )
        )

    def captured(self, developer_user_id: UUID) -> list[tuple[str, str, int]]:
        # Cộng trong DB: đọc cả sổ về thì trang thu nhập chậm dần theo số run của sàn.
        runs = runs_of(rentals_sold_by(developer_user_id))
        rows = self._db.execute(
            select(
                LedgerEntry.currency,
                LedgerEntry.account,
                func.sum(LedgerEntry.amount_minor),
            )
            .join(LedgerTransaction, LedgerTransaction.id == LedgerEntry.transaction_id)
            .where(
                LedgerTransaction.kind == "capture", LedgerTransaction.run_id.in_(runs)
            )
            .group_by(LedgerEntry.currency, LedgerEntry.account)
        )
        return [(currency, account, int(total)) for currency, account, total in rows]

    def _insert(self, entry: Entry) -> None:
        transaction = LedgerTransaction(
            kind=entry.kind, run_id=entry.run_id, reason=entry.reason
        )
        self._db.add(transaction)
        self._db.flush()
        self._db.add_all(
            LedgerEntry(
                transaction_id=transaction.id,
                line=line,
                account=posting.account,
                side=posting.side,
                amount_minor=posting.amount_minor,
                currency=entry.rental.currency,
            )
            for line, posting in enumerate(entry.postings, start=1)
        )
        self._db.flush()

    def _slot(self, run_id: UUID, kind: str) -> Entry | None:
        """Hold của run, hoặc bút toán chốt (capture và release dùng chung một chỗ)."""
        kinds = ("hold",) if kind == "hold" else SETTLEMENTS
        found = self._load(
            select(LedgerTransaction).where(
                LedgerTransaction.run_id == run_id, LedgerTransaction.kind.in_(kinds)
            )
        )
        return found[0] if found else None

    def _load(self, statement: Select) -> tuple[Entry, ...]:
        transactions = self._db.scalars(statement).all()
        if not transactions:
            return ()
        postings: dict[UUID, list[Posting]] = defaultdict(list)
        for line in self._db.scalars(
            select(LedgerEntry)
            .where(LedgerEntry.transaction_id.in_([t.id for t in transactions]))
            .order_by(LedgerEntry.transaction_id, LedgerEntry.line)
        ):
            postings[line.transaction_id].append(
                Posting(line.account, line.side, line.amount_minor)
            )
        terms = self._terms({t.run_id for t in transactions})
        return tuple(
            Entry(t.run_id, terms[t.run_id], t.kind, tuple(postings[t.id]), t.reason)
            for t in transactions
        )

    def _terms(self, run_ids: Iterable[UUID]) -> dict[UUID, RentalSnapshot]:
        rentals = rentals_of_runs(self._db, run_ids)
        terms = rental_terms(self._db, set(rentals.values()))
        return {run_id: terms[rental_id] for run_id, rental_id in rentals.items()}
