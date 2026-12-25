import { money } from "./format";
import type { LedgerEntry, Rental } from "./types";

/** BR-21: làm tròn nửa lên theo đơn vị tiền nhỏ nhất, như ledger. */
export function cancellation(rental: Pick<Rental, "price" | "cancel_charge_percent">): string {
  const { price, cancel_charge_percent: percent } = rental;
  const fee = Number((BigInt(price.amountMinor) * BigInt(percent) + 50n) / 100n);
  return fee
    ? `Cancelling is free until the machine accepts the task. After that you pay ${money(fee, price.currency)} (${percent}% of the price, rounded).`
    : "Cancelling is free.";
}

/** Tiền thật sự thu của người thuê: phần chuyển cho developer và nền tảng trong bút toán capture. */
export function chargedMinor(ledger: LedgerEntry[]): { amount: number; currency: string } | null {
  const capture = ledger.find((entry) => entry.kind === "capture");
  if (!capture) return null;
  const amount = capture.postings.reduce(
    (sum, p) => (p.side === "credit" && (p.account === "developer" || p.account === "platform") ? sum + p.amount_minor : sum),
    0,
  );
  return { amount, currency: capture.currency };
}
