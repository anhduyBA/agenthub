"""Gọi Model Gateway theo ADR 0002. Chỉ dùng thư viện chuẩn để image nhỏ."""
import json
import os
import re
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def chat(messages, *, temperature=0.0, max_tokens=1024, timeout=60):
    url = os.environ.get("AGENTHUB_GATEWAY_URL", "").rstrip("/")
    if not url:
        raise LLMError("AGENTHUB_GATEWAY_URL chưa được đặt")
    body = json.dumps({
        "model": os.environ.get("AGENTHUB_MODEL", "claude-sonnet-5-5"),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }).encode()
    req = urllib.request.Request(
        url + "/v1/chat/completions", data=body, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + os.environ.get("AGENTHUB_RUN_TOKEN", "")})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise LLMError(f"Gateway trả lỗi {e.code}: {e.read()[:300]!r}") from e
    except urllib.error.URLError as e:
        raise LLMError(f"Không gọi được gateway: {e.reason}") from e
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise LLMError("Phản hồi gateway sai định dạng") from e


def chat_json(messages, **kw):
    """Gọi model và lấy object JSON đầu tiên trong câu trả lời."""
    text = chat(messages, **kw)
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise LLMError("Model không trả JSON")
    return json.loads(m.group(0))
