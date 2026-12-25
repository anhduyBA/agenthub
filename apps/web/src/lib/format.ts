/** 500 USD minor -> "5.00 USD". Số chữ số lẻ theo từng loại tiền (JPY không có). */
export function money(minor: number, currency: string): string {
  let digits = 2;
  try {
    digits = new Intl.NumberFormat("en", { style: "currency", currency }).resolvedOptions()
      .maximumFractionDigits ?? 2;
  } catch {
    // Mã tiền lạ: giữ 2 chữ số.
  }
  // Tách phần lẻ trước khi định dạng để không mất một xu ở sát giới hạn số nguyên.
  const raw = Math.abs(minor).toString().padStart(digits + 1, "0");
  const whole = Number(raw.slice(0, raw.length - digits)).toLocaleString("en-US");
  const fraction = digits ? "." + raw.slice(-digits) : "";
  return `${minor < 0 ? "-" : ""}${whole}${fraction} ${currency}`;
}

const pad = (n: number) => String(n).padStart(2, "0");
export function dateTime(value: string | number): string {
  const d = new Date(value);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** invoice_number, invoiceNumber -> "Invoice number" */
export function label(key: string): string {
  const words = key.replace(/([a-z0-9])([A-Z])/g, "$1 $2").replace(/[_-]+/g, " ").trim().toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/**
 * Postgres JSONB xếp lại khoá theo độ dài nên output không còn thứ tự của manifest.
 * Các trường của hai agent demo theo đúng outputSchema; trường lạ đứng sau, giữ nguyên thứ tự.
 */
const FIELD_ORDER = [
  "vendor", "invoice_number", "date", "currency", "subtotal", "tax", "total", "line_items", "warnings",
  "description", "quantity", "amount",
  "language", "category", "escalate", "escalate_reason", "reply",
];
const rank = (key: string) => {
  const index = FIELD_ORDER.indexOf(key);
  return index < 0 ? FIELD_ORDER.length : index;
};
export const inOrder = (keys: string[]): string[] => [...keys].sort((a, b) => rank(a) - rank(b));

export const retention = (days: number): string =>
  days === 0
    ? "The developer states that task data is deleted when the task ends"
    : `The developer states that task data is kept for ${days} ${days === 1 ? "day" : "days"}`;

export function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${pad(s % 60)}`;
}
