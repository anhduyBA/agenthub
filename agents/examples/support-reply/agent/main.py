"""Support reply: soạn trả lời khách hàng song ngữ (Anh / Trung phồn thể) dựa trên kho kiến thức.

Input:  {"message": "<tin nhắn của khách>", "kb": ["<đoạn chính sách>", ...], "company": "<tên>"}
Output: {"language": "en" | "zh-Hant", "category": <một trong CATEGORIES>,
         "escalate": bool, "escalate_reason": str | null, "reply": str}

Ngôn ngữ, danh mục hợp lệ và quy tắc chuyển người thật được kiểm tra bằng code;
model chỉ phân loại và viết câu trả lời.
"""

import re

from model import chat_json

CATEGORIES = ("billing", "refund", "technical", "account", "other")

# Tin nhắn có các từ này luôn chuyển cho người thật, model nói gì cũng vậy
ESCALATE_PATTERNS = [
    r"\blawyer\b",
    r"\blegal action\b",
    r"\bsue\b",
    r"\bpolice\b",
    r"\bfraud\b",
    r"\bscam\b",
    r"\bconsumer council\b",
    r"\bchargeback\b",
    "律師",
    "法律行動",
    "報警",
    "警察",
    "詐騙",
    "騙案",
    "消委會",
    "投訴",
]

SYSTEM = (
    "You are a customer support assistant for {company}, a Hong Kong business. "
    "Answer ONLY from the knowledge base below. If the knowledge base does not cover the "
    "question, say a colleague will follow up and set escalate to true. Never promise refunds, "
    "discounts or dates that the knowledge base does not state.\n"
    "Reply language: {language_name}. Keep the reply under 120 words, polite and concrete.\n"
    "Return ONE JSON object only: "
    '{{"category": one of {categories}, "escalate": true|false, '
    '"escalate_reason": string or null, "reply": string}}\n\n'
    "Knowledge base:\n{kb}"
)


def detect_language(text):
    """zh-Hant nếu chữ Hán chiếm từ 30% số ký tự chữ trở lên, ngược lại en."""
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    letters = len(re.findall(r"[A-Za-z]", text)) + cjk
    return "zh-Hant" if letters and cjk / letters >= 0.3 else "en"


def must_escalate(text):
    for pat in ESCALATE_PATTERNS:
        if re.search(pat, text, re.I):
            return pat.replace(r"\b", "")
    return None


def run(payload):
    message = (payload.get("message") or "").strip()
    if not message:
        raise ValueError("thiếu trường 'message'")
    kb = [str(k) for k in payload.get("kb") or []]
    company = payload.get("company") or "our company"
    language = detect_language(message)

    raw = chat_json(
        [
            {
                "role": "system",
                "content": SYSTEM.format(
                    company=company,
                    language_name="Traditional Chinese (Hong Kong)"
                    if language == "zh-Hant"
                    else "English",
                    categories=list(CATEGORIES),
                    kb="\n".join(f"- {k}" for k in kb) or "(empty)",
                ),
            },
            {"role": "user", "content": message[:4000]},
        ]
    )

    category = raw.get("category") if raw.get("category") in CATEGORIES else "other"
    escalate = bool(raw.get("escalate"))
    reason = raw.get("escalate_reason") or None
    hit = must_escalate(message)
    if hit:
        escalate, reason = True, f"message contains a sensitive term: {hit}"
    if not kb and not escalate:
        escalate, reason = True, "no knowledge base to answer from"

    reply = (raw.get("reply") or "").strip()
    if language == "zh-Hant" and not re.search(r"[\u3400-\u9fff]", reply):
        # Model trả sai ngôn ngữ: không gửi cho khách, chuyển người thật
        escalate, reason = True, "reply is in the wrong language"
    return {
        "language": language,
        "category": category,
        "escalate": escalate,
        "escalate_reason": reason if escalate else None,
        "reply": reply,
    }
