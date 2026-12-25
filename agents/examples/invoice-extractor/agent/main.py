"""Invoice extractor: đọc văn bản hoá đơn (Anh hoặc Trung phồn thể), trả dữ liệu có cấu trúc.

Input:  {"text": "<nội dung hoá đơn>"}
Output: {"vendor", "invoice_number", "date" (YYYY-MM-DD), "currency" (ISO 4217),
         "subtotal", "tax", "total", "line_items": [{"description", "quantity", "amount"}],
         "warnings": [...]}

Model chỉ đọc và trích. Phần chuẩn hoá số tiền, tiền tệ, ngày và đối chiếu tổng
được làm bằng code để kết quả ổn định và kiểm tra được.
"""

import re
from datetime import datetime

from model import chat_json

SYSTEM = (
    "You extract data from invoices. Reply with ONE JSON object only, no prose. "
    "Keys: vendor, invoice_number, date, currency, subtotal, tax, total, "
    "line_items (list of {description, quantity, amount}). "
    "Copy values exactly as written on the invoice; use null when a value is missing. "
    "A count written next to an item, such as 'x 12' or '3箱', is its quantity: put the number "
    "in quantity and leave it out of description. "
    "Do not compute or guess values that are not on the invoice."
)

CURRENCY_ALIASES = {
    "HK$": "HKD",
    "HKD": "HKD",
    "港幣": "HKD",
    "港元": "HKD",
    "US$": "USD",
    "USD": "USD",
    "美元": "USD",
    "RMB": "CNY",
    "CNY": "CNY",
    "人民幣": "CNY",
    "¥": "CNY",
    "€": "EUR",
    "EUR": "EUR",
    "£": "GBP",
    "GBP": "GBP",
    "S$": "SGD",
    "SGD": "SGD",
    "VND": "VND",
    "₫": "VND",
}

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%Y年%m月%d日",
)


def parse_amount(value):
    """'HK$1,250.50' -> 1250.5 ; '(120.00)' -> -120.0 ; None giữ None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    s = str(value).strip()
    negative = s.startswith("(") and s.endswith(")") or s.startswith("-")
    digits = re.sub(r"[^0-9.]", "", s.replace(",", ""))
    if not digits or digits.count(".") > 1:
        return None
    amount = round(float(digits), 2)
    return -amount if negative else amount


def normalize_currency(value, text=""):
    for raw in (value, text):
        if not raw:
            continue
        s = str(raw).upper()  # upper() không đổi chữ Hán
        # Ưu tiên ký hiệu dài trước, để "HK$" không bị nhận thành "$" hay "S$"
        for alias in sorted(CURRENCY_ALIASES, key=len, reverse=True):
            if alias.upper() in s:
                return CURRENCY_ALIASES[alias]
    return None


def normalize_date(value):
    if not value:
        return None
    s = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def run(payload):
    text = (payload.get("text") or "").strip()
    if not text:
        raise ValueError("thiếu trường 'text'")

    raw = chat_json(
        [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": text[:20000]},
        ]
    )

    items = []
    for it in raw.get("line_items") or []:
        if not isinstance(it, dict):
            continue
        qty = it.get("quantity")
        items.append(
            {
                "description": (it.get("description") or "").strip(),
                "quantity": parse_amount(qty) if qty is not None else None,
                "amount": parse_amount(it.get("amount")),
            }
        )

    out = {
        "vendor": (raw.get("vendor") or "").strip() or None,
        "invoice_number": (str(raw.get("invoice_number") or "").strip()) or None,
        "date": normalize_date(raw.get("date")),
        "currency": normalize_currency(raw.get("currency"), text),
        "subtotal": parse_amount(raw.get("subtotal")),
        "tax": parse_amount(raw.get("tax")),
        "total": parse_amount(raw.get("total")),
        "line_items": items,
        "warnings": [],
    }

    if raw.get("date") and not out["date"]:
        out["warnings"].append(f"could not read the date: {raw.get('date')}")
    if out["total"] is None:
        out["warnings"].append("total amount not found")
    amounts = [i["amount"] for i in items if i["amount"] is not None]
    if out["total"] is not None and amounts:
        expected = round(sum(amounts) + (out["tax"] or 0), 2)
        if abs(expected - out["total"]) > 0.01:
            out["warnings"].append(
                f"line items plus tax ({expected}) differ from the invoice total ({out['total']})"
            )
    return out
