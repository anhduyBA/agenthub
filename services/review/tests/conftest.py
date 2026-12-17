"""Fake Model Gateway: trả câu trả lời dựng sẵn để test chạy không cần mạng và không tốn tiền."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
EXAMPLES = ROOT / "agents" / "examples"
FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "fake_llm.json").read_text(encoding="utf-8"))


class FakeGateway:
    def __init__(self):
        self.requests = []
        self.override = None  # chuỗi trả về cho mọi request, để giả lập model trả sai

    def answer(self, body):
        if self.override is not None:
            return self.override
        text = "\n".join(m.get("content", "") for m in body.get("messages", []))
        for fx in FIXTURES:
            if fx["match"] in text:
                return fx["response"]
        return None


@pytest.fixture
def gateway(monkeypatch):
    fake = FakeGateway()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            fake.requests.append({"path": self.path, "auth": self.headers.get("Authorization"),
                                  "model": body.get("model")})
            content = fake.answer(body) if self.path == "/v1/chat/completions" else None
            if content is None:
                self.send_response(404)
                self.end_headers()
                return
            data = json.dumps({"choices": [{"message": {"role": "assistant", "content": content}}],
                               "usage": {"prompt_tokens": 100, "completion_tokens": 50}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("AGENTHUB_GATEWAY_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.setenv("AGENTHUB_EVAL_RUN_TOKEN", "test-token")
    yield fake
    srv.shutdown()
