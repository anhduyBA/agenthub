"""Local, stateless example server. No credentials or external services required."""

import argparse
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import yaml

SPEC = Path(__file__).resolve().parents[1] / "openapi/agenthub.v1.yaml"


def routes():
    for path, operations in yaml.safe_load(SPEC.read_text(encoding="utf8"))[
        "paths"
    ].items():
        for method, operation in operations.items():
            for status, response in operation["responses"].items():
                if status.startswith("2"):
                    mime, media = next(iter(response["content"].items()))
                    pattern = re.escape(path).replace(r"\{id\}", "[^/]+")
                    yield (
                        method.upper(),
                        re.compile(pattern),
                        int(status),
                        mime,
                        media["example"],
                    )


class Mock(BaseHTTPRequestHandler):
    examples = list(routes())

    def send_example(self, status, mime, data):
        body = (data if mime == "text/event-stream" else json.dumps(data)).encode()
        self.send_response(status)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Authorization, Content-Type, Idempotency-Key, Last-Event-ID",
        )
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_example(200, "application/json", {})

    def do_GET(self):
        for method, path, status, mime, data in self.examples:
            if method == self.command and path.fullmatch(urlsplit(self.path).path):
                return self.send_example(status, mime, data)
        self.send_example(
            404, "application/json", {"code": "not_found", "message": "No HTTP example"}
        )

    do_POST = do_GET


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=4010)
    server = ThreadingHTTPServer(("127.0.0.1", parser.parse_args().port), Mock)
    print(f"AgentHub mock http://127.0.0.1:{server.server_port}/v1/agents", flush=True)
    server.serve_forever()
