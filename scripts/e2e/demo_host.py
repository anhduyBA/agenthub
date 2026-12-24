"""Host tối thiểu chạy agent mẫu của Duy qua adapter local process của Tâm.

Dùng để ghép trọn luồng khi chưa có lệnh `agenthub host login/serve`. Chỉ biết đúng một
agent trong agents/examples, chạy mỗi lúc một run, không tự kết nối lại.

    python -m scripts.e2e.demo_host pair --base-url URL --code MA --state host.json
    python -m scripts.e2e.demo_host serve --base-url URL --state host.json
"""

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Lock, Thread
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from agenthub_host import LocalProcessAdapter, LocalRunRequest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from agenthub_review import load_manifest

from .scenario1 import FRAME, ROOT

EXAMPLES = ROOT / "agents/examples"
AGENT = "invoice-extractor"
HEARTBEAT_SECONDS = float(os.getenv("HEARTBEAT_SECONDS", "15"))
MODEL_VARIABLES = ("AGENTHUB_MODEL", "AGENTHUB_MODEL_KEY", "AGENTHUB_FAKE_MODEL")
ACK_TIMEOUT_SECONDS = 10


def check_url(base_url: str) -> str:
    url = urlsplit(base_url)
    if url.scheme != "https" and url.hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("Máy chủ ở xa phải dùng https/wss")
    return base_url.rstrip("/")


def save(path: Path, state: dict) -> None:
    """Thay file nguyên khối, quyền 600 ngay từ lúc tạo vì trong đó có device token.

    Windows dùng quyền của thư mục chứa file.
    """
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with open(descriptor, "w", encoding="utf8") as file:
        json.dump(state, file)
    os.replace(temporary, path)


def pair(base_url: str, code: str, name: str, state: Path) -> None:
    response = httpx.post(
        base_url + "/v1/hosts/pair",
        headers={"Idempotency-Key": str(uuid4())},
        json={"pairing_code": code, "name": name},
        timeout=15,
    )
    response.raise_for_status()
    save(state, {**response.json(), "seen_runs": []})
    print(f"host_id={response.json()['host_id']} paired")


class DemoHost:
    def __init__(self, base_url: str, state: Path):
        self.base_url, self.state_path = base_url, state
        self.state = json.loads(state.read_text(encoding="utf8"))
        manifest, self.digest = load_manifest(EXAMPLES / AGENT / "agenthub.yaml")
        self.timeout = manifest["spec"]["execution"]["timeoutSeconds"]
        self.stop = Event()
        self.lock = Lock()
        self.launching = Lock()  # Huỷ và mở tiến trình không được chen nhau.
        self.session_seq = 0
        self.run = None  # Run đang giữ: offer, seq, ACK đã nhận, tiến trình.

    def send(self, kind: str, run: dict | None = None, **fields) -> str:
        with self.lock:
            if run is None:
                self.session_seq += 1
                seq = self.session_seq
            else:
                run["seq"] += 1
                seq = run["seq"]
                fields["lease_id"] = run["offer"]["lease_id"]
            message = {
                "v": 1,
                "type": kind,
                "event_id": str(uuid4()),
                "run_id": run["offer"]["run_id"] if run else None,
                "seq": seq,
                "sent_at": datetime.now(UTC).isoformat(),
                **fields,
            }
            FRAME.validate(message)
            if run is not None:
                run["acks"][message["event_id"]] = Event()
            self.ws.send(json.dumps(message, ensure_ascii=False))
            return message["event_id"]

    def confirmed(self, run: dict, event_id: str) -> bool:
        return (
            run["acks"][event_id].wait(ACK_TIMEOUT_SECONDS) and not self.stop.is_set()
        )

    def remember(self, run_id: str) -> None:
        """Ghi xuống đĩa trước khi mở tiến trình: khởi động lại cũng không chạy trùng."""
        self.state["seen_runs"].append(run_id)
        save(self.state_path, self.state)

    def execute(self, run: dict) -> None:
        offer = run["offer"]
        run_id = offer["run_id"]
        try:
            # Chỉ mở tiến trình sau khi relay xác nhận đã ghi nhận accept.
            if not self.confirmed(run, self.send("run.accept", run)):
                return
            self.remember(run_id)
            self.send("run.started", run)
            deadline = datetime.fromisoformat(offer["deadline_at"])
            left = (deadline - datetime.now(UTC)).total_seconds()
            environment = {k: os.environ[k] for k in MODEL_VARIABLES if k in os.environ}
            environment["AGENTHUB_DEADLINE_AT"] = offer["deadline_at"]
            request = LocalRunRequest(
                run_id=run_id,
                command=[sys.executable, str(EXAMPLES / "local_process.py"), AGENT],
                agent_dir=EXAMPLES,
                input=offer["input"],
                timeout_seconds=max(0.1, min(self.timeout, left)),
                environment=environment,
            )
            with self.launching:
                if run["cancelled"]:
                    self.send("run.cancelled", run)
                    return
                if left <= 0:
                    self.send("run.failed", run, code="timed_out")
                    return
                run["handle"] = handle = LocalProcessAdapter().start(request)
            result = handle.wait()
            print(f"run_id={run_id} adapter={result.status} code={result.error_code}")
            if result.status == "succeeded":
                event_id = self.send("run.result", run, output=result.output)
            elif result.status == "cancelled":
                event_id = self.send("run.cancelled", run)
            else:
                code = result.error_code
                if code not in ("timed_out", "invalid_output"):
                    code = "adapter_failed"
                event_id = self.send("run.failed", run, code=code)
            self.confirmed(run, event_id)
        except ConnectionClosed:
            if "handle" in run:
                run["handle"].cancel()
        finally:
            self.run = None

    def on_offer(self, offer: dict) -> None:
        run = {"offer": offer, "seq": 0, "acks": {}, "cancelled": False}
        if offer["run_id"] in self.state["seen_runs"]:
            return  # Offer lặp không được mở tiến trình thứ hai.
        if self.run is not None or offer["agent_version_digest"] != self.digest:
            self.send("run.reject", run, code="offer_rejected")
            return
        self.run = run
        Thread(target=self.execute, args=(run,), daemon=True).start()

    def on_cancel(self, run_id: str) -> None:
        run = self.run
        if run is not None and run["offer"]["run_id"] == run_id:
            with self.launching:
                run["cancelled"] = True
            if "handle" in run:
                run["handle"].cancel()

    def beat(self) -> None:
        while not self.stop.wait(HEARTBEAT_SECONDS):
            try:
                self.send("host.heartbeat")
            except ConnectionClosed:
                return

    def serve(self) -> int:
        with connect(
            self.base_url.replace("http", "ws", 1) + "/v1/hosts/session",
            additional_headers={
                "Authorization": f"Bearer {self.state['device_token']}"
            },
            max_size=256 * 1024,
        ) as self.ws:
            self.send(
                "host.hello",
                host_id=self.state["host_id"],
                agent_version_digests=[self.digest],
            )
            print(f"host_id={self.state['host_id']} connected digest={self.digest}")
            Thread(target=self.beat, daemon=True).start()
            try:
                for raw in self.ws:
                    message = json.loads(raw)
                    FRAME.validate(message)
                    kind, run = message["type"], self.run
                    if kind == "run.offer":
                        self.on_offer(message)
                    elif kind == "run.ack" and run is not None:
                        if message["ack_event_id"] in run["acks"]:
                            run["acks"][message["ack_event_id"]].set()
                    elif kind == "run.cancel":
                        self.on_cancel(message["run_id"])
                    elif kind == "error":
                        print(
                            f"relay error code={message['code']}: {message['message']}"
                        )
            except ConnectionClosed as closed:
                print(f"disconnected: {closed}")
            finally:
                self.stop.set()
                if self.run is not None:
                    self.on_cancel(self.run["offer"]["run_id"])
                    until = time.monotonic() + 5
                    while self.run is not None and time.monotonic() < until:
                        time.sleep(0.05)
        return 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["pair", "serve"])
    parser.add_argument("--base-url", required=True, type=check_url)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--code")
    parser.add_argument("--name", default="Duy laptop")
    args = parser.parse_args()
    if args.command == "pair":
        if not args.code:
            parser.error("pair cần --code")
        pair(args.base_url, args.code, args.name, args.state)
        return 0
    return DemoHost(args.base_url, args.state).serve()


if __name__ == "__main__":
    sys.exit(main())
