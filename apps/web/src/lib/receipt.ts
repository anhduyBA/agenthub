import type { LedgerEntry } from "./types";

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
