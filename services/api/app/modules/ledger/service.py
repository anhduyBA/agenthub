from collections import Counter, defaultdict
from uuid import UUID

from .domain import Account, Earnings, Entry, LedgerConflict, Posting, RentalSnapshot
from .repository import LedgerRepository


class Ledger:
    def __init__(self, repository: LedgerRepository):
        self._repository = repository

    def journal(self, run_id: UUID) -> tuple[Entry, ...]:
        return self._repository.journal(run_id)

    def _post(self, entry: Entry) -> Entry:
        winner = self._repository.append_once(entry)
        if winner != entry:
            raise LedgerConflict("Changed retry or run already settled differently")
        return winner

    def hold(self, run_id: UUID, rental: RentalSnapshot) -> Entry:
        postings = (
            Posting("payer", "debit", rental.amount_minor),
            Posting("reserved", "credit", rental.amount_minor),
        )
        return self._post(Entry(run_id, rental, "hold", postings))

    def _held_terms(self, run_id: UUID) -> RentalSnapshot:
        journal = self.journal(run_id)
        if not journal:
            raise LedgerConflict("Run has no hold")
        return journal[0].rental

    def capture(self, run_id: UUID, percent: int = 100) -> Entry:
        """Thu `percent`% giá đã giữ và trả phần còn lại cho người thuê (BR-21).

        Khoản thu làm tròn về 0 thì nhả hết, không thu tối thiểu.
        """
        if type(percent) is not int or not 1 <= percent <= 100:
            raise ValueError("percent must be an integer in 1..100")
        rental = self._held_terms(run_id)
        gross = (rental.amount_minor * percent + 50) // 100
        if gross == 0:
            return self.release(run_id, "cancelled")
        # Protocol v1: round the platform fee half up once. Developer gets the rest.
        fee = (gross * rental.fee_bps + 5_000) // 10_000
        postings = [Posting("reserved", "debit", rental.amount_minor)]
        if gross > fee:
            postings.append(Posting("developer", "credit", gross - fee))
        if fee:
            postings.append(Posting("platform", "credit", fee))
        if rental.amount_minor > gross:
            postings.append(Posting("payer", "credit", rental.amount_minor - gross))
        return self._post(Entry(run_id, rental, "capture", tuple(postings)))

    def release(self, run_id: UUID, reason: str) -> Entry:
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("Release requires a reason")
        rental = self._held_terms(run_id)
        postings = (
            Posting("reserved", "debit", rental.amount_minor),
            Posting("payer", "credit", rental.amount_minor),
        )
        return self._post(Entry(run_id, rental, "release", postings, reason))

    def balance(
        self, account: Account, currency: str, user_id: UUID | None = None
    ) -> int:
        """Credits minus debits. Payer and developer accounts are per user."""
        if account not in ("payer", "developer", "reserved", "platform"):
            raise ValueError("Unknown account")
        if (account in ("payer", "developer")) != (user_id is not None):
            raise ValueError("Only payer and developer require user_id")
        total = 0
        for entry in self._repository.entries():
            terms = entry.rental
            if terms.currency != currency:
                continue
            if account == "payer" and terms.renter_user_id != user_id:
                continue
            if account == "developer" and terms.developer_user_id != user_id:
                continue
            total += sum(p.signed for p in entry.postings if p.account == account)
        return total

    def earnings(self, developer_user_id: UUID) -> list[Earnings]:
        totals = defaultdict(Counter)
        for entry in self._repository.entries():
            if (
                entry.kind == "capture"
                and entry.rental.developer_user_id == developer_user_id
            ):
                for posting in entry.postings:
                    totals[entry.rental.currency][posting.account] += (
                        posting.amount_minor
                    )
        return [
            Earnings(
                currency,
                sums["platform"] + sums["developer"],
                sums["platform"],
                sums["developer"],
            )
            for currency, sums in sorted(totals.items())
        ]


def on_run_state(
    ledger: Ledger,
    run_id: UUID,
    state: str,
    rental: RentalSnapshot | None = None,
    cancel_charge_percent: int = 0,
) -> Entry | None:
    """Run API validates the transition, lease and successful output before calling."""
    if state == "created":
        if rental is None:
            raise ValueError("created requires rental snapshot")
        return ledger.hold(run_id, rental)
    if state in ("offered", "accepted", "running"):
        return None
    if state == "succeeded":
        return ledger.capture(run_id)
    if state == "cancelled" and cancel_charge_percent:
        return ledger.capture(run_id, cancel_charge_percent)
    if state in ("failed", "unavailable", "cancelled", "timed_out", "interrupted"):
        return ledger.release(run_id, state)
    raise ValueError("Unknown run state")
