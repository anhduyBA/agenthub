"""Outbound WSS session: hello, heartbeat, runs, cancel, reconnect.

One reader loop, one heartbeat thread and one thread per run. A run belongs to the
session that offered it: when that session ends the relay interrupts the run, so the
agent is stopped and its result is dropped instead of being sent on a new session.
"""

import logging
import os
import time
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from threading import Condition, Event, Lock, Thread

from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException
from websockets.sync.client import connect

from . import protocol
from .config import AgentConfig, HostConfig
from .local_process import KILL_GRACE_SECONDS, LocalProcessAdapter
from .models import LocalRunRequest
from .store import RunJournal

logger = logging.getLogger("agenthub.host")

HEARTBEAT_SECONDS = 15.0  # BR-18
RECONNECT_MAX_SECONDS = 60.0  # BR-45
ACK_SECONDS = 10.0
# The relay may offer the next run while the previous process is still being stopped.
SLOT_WAIT_SECONDS = KILL_GRACE_SECONDS + 1
FATAL_CLOSE = {
    4403: "this device was revoked. Pair it again: agenthub host login",
    4409: "another agenthub host is running with the same device",
    1008: "the server refused the protocol. Update agenthub-host",
}


class HostStopped(RuntimeError):
    """The host must not reconnect."""


class Run:
    def __init__(self, offer: dict, agent: AgentConfig | None):
        self.offer = offer
        self.agent = agent
        self.id: str = offer["run_id"]
        # Trust durations, not the local clock: the relay clock governs both limits.
        self._received = time.monotonic()
        sent = datetime.fromisoformat(offer["sent_at"])
        expires = datetime.fromisoformat(offer["offer_expires_at"])
        deadline = datetime.fromisoformat(offer["deadline_at"])
        self._accept = (expires - sent).total_seconds()
        self._deadline = (deadline - sent).total_seconds()
        self.seq = 0
        self.finished = False
        self.acks: dict[str, Event] = {}
        self.acked: set[str] = set()
        self.stopped: str | None = None  # cancel, lease or session
        self._handle = None
        self._launch = Lock()  # Stopping and starting the process never interleave.

    def accept_left(self) -> float:
        return self._accept - (time.monotonic() - self._received)

    def time_left(self) -> float:
        return self._deadline - (time.monotonic() - self._received)

    def start(self, request: LocalRunRequest):
        with self._launch:
            if self.stopped:
                return None
            self._handle = LocalProcessAdapter().start(request)
            return self._handle

    def stop(self, reason: str) -> None:
        """May block for the kill grace period."""
        with self._launch:
            self.stopped = self.stopped or reason
            handle = self._handle
        for event in list(self.acks.values()):
            event.set()
        if handle is not None:
            handle.cancel()


class Session:
    def __init__(self, ws):
        self.ws = ws
        self.runs: dict[str, Run] = {}
        self.closed = Event()
        self._lock = Lock()  # Frames leave in the order of their sequence numbers.
        self._seq = 0

    def send(self, kind: str, **fields) -> None:
        with self._lock:
            self._seq += 1
            self.ws.send(protocol.build(kind, None, self._seq, **fields)[1])

    def send_run(self, run: Run, kind: str, *, final=False, **fields) -> str | None:
        """Return the event_id, or None when the run already sent its last frame."""
        with self._lock:
            if run.finished:
                return None
            event_id, text = protocol.build(
                kind, run.id, run.seq + 1, lease_id=run.offer["lease_id"], **fields
            )
            run.seq += 1
            run.finished = final
            run.acks[event_id] = Event()
            self.ws.send(text)
            return event_id

    def confirmed(self, run: Run, event_id: str) -> bool:
        run.acks[event_id].wait(ACK_SECONDS)
        return event_id in run.acked


class Host:
    def __init__(
        self,
        server: str,
        host_id: str,
        token: str,
        config: HostConfig,
        journal: RunJournal,
        *,
        heartbeat_seconds: float = HEARTBEAT_SECONDS,
        environ: Mapping[str, str] = os.environ,
        show_agent_logs: bool = False,
    ):
        self.url = server.replace("http", "ws", 1) + "/v1/hosts/session"
        self.host_id = host_id
        self.config = config
        self.journal = journal
        self.heartbeat_seconds = heartbeat_seconds
        self.environ = environ
        self.show_agent_logs = show_agent_logs
        self._token = token
        self._room = Condition()
        self._busy: Counter[str] = Counter()  # Running tasks by agent digest.

    # --- Connection -----------------------------------------------------------

    def serve(self) -> None:
        """Stay connected until interrupted. Raise HostStopped if retrying is useless."""
        delay = 1.0
        while True:
            started = time.monotonic()
            try:
                self._connect()
            except InvalidStatus as exc:
                status = exc.response.status_code
                if status in (401, 403):
                    raise HostStopped(
                        f"the server rejected this device (HTTP {status}). "
                        "Pair it again: agenthub host login"
                    ) from None
                logger.warning("Connection refused http_status=%s", status)
            except ConnectionClosed as exc:
                code = exc.rcvd.code if exc.rcvd else 1006
                if code in FATAL_CLOSE:
                    raise HostStopped(FATAL_CLOSE[code]) from None
                logger.warning("Disconnected close_code=%s", code)
            except (OSError, WebSocketException) as exc:
                logger.warning("Cannot connect error=%s", type(exc).__name__)
            if time.monotonic() - started > RECONNECT_MAX_SECONDS:
                delay = 1.0
            logger.info("Reconnecting in %.0f s", delay)
            time.sleep(delay)
            delay = min(delay * 2, RECONNECT_MAX_SECONDS)

    def _connect(self) -> None:
        with connect(
            self.url,
            additional_headers={"Authorization": f"Bearer {self._token}"},
            max_size=protocol.MAX_FRAME_BYTES,
            open_timeout=10,
            close_timeout=2,
        ) as ws:
            session = Session(ws)
            try:
                session.send(
                    "host.hello",
                    host_id=self.host_id,
                    agent_version_digests=list(self.config.agents),
                )
                logger.info(
                    "Connected host_id=%s agents=%d",
                    self.host_id,
                    len(self.config.agents),
                )
                Thread(target=self._beat, args=(session,), daemon=True).start()
                while True:
                    try:
                        # A timeout keeps Ctrl+C working on Windows.
                        raw = ws.recv(timeout=1)
                    except TimeoutError:
                        continue
                    self._on_frame(session, raw)
            finally:
                session.closed.set()
                self._stop_runs(session)

    def _beat(self, session: Session) -> None:
        while not session.closed.wait(self.heartbeat_seconds):
            try:
                session.send("host.heartbeat")
            except ConnectionClosed:
                return

    def _stop_runs(self, session: Session) -> None:
        """No agent of a lost session may overlap the runs of the next one."""
        for run in list(session.runs.values()):
            self._stop(run, "session")
        until = time.monotonic() + SLOT_WAIT_SECONDS
        while session.runs and time.monotonic() < until:
            time.sleep(0.02)

    # --- Frames from the relay --------------------------------------------------

    def _on_frame(self, session: Session, raw: str | bytes) -> None:
        frame = protocol.parse(raw)
        if frame is None:
            logger.warning("Ignored a frame that does not match run v1")
            return
        kind, run = frame["type"], session.runs.get(frame["run_id"])
        if run is not None and frame.get("lease_id") not in (
            None,
            run.offer["lease_id"],
        ):
            logger.warning("Ignored %s with another lease run_id=%s", kind, run.id)
        elif kind == "run.offer":
            self._on_offer(session, frame)
        elif kind == "run.ack":
            if run is not None and frame["ack_event_id"] in run.acks:
                run.acked.add(frame["ack_event_id"])
                run.acks[frame["ack_event_id"]].set()
        elif kind == "run.cancel":
            self._on_cancel(session, frame["run_id"], run)
        elif kind == "error":
            logger.warning(
                "Relay error run_id=%s code=%s: %s",
                frame["run_id"],
                frame["code"],
                frame["message"],
            )
            if run is not None:
                # The relay no longer honours this lease, so the work is worthless.
                self._stop(run, "lease")

    def _on_offer(self, session: Session, offer: dict) -> None:
        agent = self.config.agents.get(offer["agent_version_digest"])
        run = Run(offer, agent)
        try:
            # On disk before the acceptance: a crash can never lead to a second start.
            fresh = self.journal.claim(run.id)
        except Exception as exc:
            logger.error("Cannot write the run journal error=%s", type(exc).__name__)
            session.send_run(run, "run.reject", final=True, code="internal_error")
            return
        if not fresh:
            logger.info("Ignored a repeated offer run_id=%s", run.id)
            return
        if agent is None:
            self.journal.update(run.id, "rejected")
            session.send_run(run, "run.reject", final=True, code="offer_rejected")
            return
        session.runs[run.id] = run
        Thread(target=self._work, args=(session, run), daemon=True).start()

    def _on_cancel(self, session: Session, run_id: str, run: Run | None) -> None:
        if run is not None:
            logger.info("Cancel requested run_id=%s", run_id)
            self._stop(run, "cancel")
            return
        # Only finished runs are missing here, and their outcome does not change.
        if self.journal.state(run_id) is None:
            code, text = "not_found", "Unknown run"
        else:
            code, text = "conflict", "Run already finished"
        session.send("error", code=code, message=f"{text} {run_id}")

    @staticmethod
    def _stop(run: Run, reason: str) -> None:
        # Stopping may take the whole grace period. Keep reading frames meanwhile.
        Thread(target=run.stop, args=(reason,), daemon=True).start()

    # --- One run ----------------------------------------------------------------

    def _take_slot(self, run: Run) -> bool:
        agent = run.agent

        def room() -> bool:
            return (
                self._busy.total() < self.config.max_parallel_tasks
                and self._busy[agent.digest] < agent.max_concurrent_runs
            )

        with self._room:
            wait = min(SLOT_WAIT_SECONDS, run.accept_left() - 1)
            if not self._room.wait_for(room, max(0, wait)):
                return False
            self._busy[agent.digest] += 1
            return True

    def _free_slot(self, run: Run) -> None:
        with self._room:
            self._busy[run.agent.digest] -= 1
            self._room.notify_all()

    def _work(self, session: Session, run: Run) -> None:
        state = "interrupted"
        try:
            state = self._handle(session, run)
        except ConnectionClosed:
            pass  # The relay ends the run itself when the session is lost.
        except Exception as exc:
            # The message could quote task data, so log only its type.
            logger.error("Run crashed run_id=%s error=%s", run.id, type(exc).__name__)
            state = "failed"
            try:
                session.send_run(run, "run.failed", final=True, code="internal_error")
            except ConnectionClosed:
                pass
        finally:
            try:
                self.journal.update(run.id, state)
            except Exception as exc:
                logger.error("Cannot write journal error=%s", type(exc).__name__)
            session.runs.pop(run.id, None)
            logger.info("Run finished run_id=%s state=%s", run.id, state)

    def _handle(self, session: Session, run: Run) -> str:
        if not self._take_slot(run):
            session.send_run(run, "run.reject", final=True, code="offer_rejected")
            return "rejected"
        try:
            if run.accept_left() <= 0:
                return "expired"  # The relay already gave up on this offer.
            # Nothing may start before the relay has committed the acceptance.
            accept = session.send_run(run, "run.accept")
            if session.confirmed(run, accept) and not run.stopped:
                self.journal.update(run.id, "running")
                session.send_run(run, "run.started")
                state, fields = self._run_agent(session, run)
            else:
                state, fields = "not_confirmed", {"code": "internal_error"}
        finally:
            # Free before the result is sent: the renter may start the next run at once.
            self._free_slot(run)

        if run.stopped == "cancel":
            state, kind, fields = "cancelled", "run.cancelled", {}
        elif run.stopped:
            return "interrupted"
        else:
            kind = "run.result" if state == "succeeded" else "run.failed"
        try:
            event_id = session.send_run(run, kind, final=True, **fields)
        except ValueError:  # Too large or not representable as a frame.
            state = "failed"
            event_id = session.send_run(
                run, "run.failed", final=True, code="invalid_output"
            )
        if not session.confirmed(run, event_id):
            logger.warning("The relay did not confirm run_id=%s", run.id)
        return state

    def _run_agent(self, session: Session, run: Run) -> tuple[str, dict]:
        agent, left = run.agent, run.time_left()
        if left <= 0:
            return "timed_out", {"code": "timed_out"}
        limit = min(agent.timeout_seconds, left)

        def progress(percent: int, message: str) -> None:
            fields = {"message": message} if message else {}
            try:
                session.send_run(run, "run.progress", percent=percent, **fields)
            except ConnectionClosed:
                pass

        environment = agent.environment(self.environ)
        deadline = datetime.now(UTC) + timedelta(seconds=limit)
        environment["AGENTHUB_DEADLINE_AT"] = deadline.isoformat()
        handle = run.start(
            LocalRunRequest(
                run_id=run.id,
                command=agent.command,
                agent_dir=agent.folder,
                input=run.offer["input"],
                timeout_seconds=limit,
                environment=environment,
                on_progress=progress,
            )
        )
        if handle is None:  # Stopped before the process was started.
            return "interrupted", {}
        logger.info("Agent started run_id=%s agent=%s", run.id, agent.name)
        result = handle.wait()
        if result.error_code and not run.stopped:
            logger.warning(
                "Agent failed run_id=%s code=%s exit_code=%s",
                run.id,
                result.error_code,
                result.exit_code,
            )
        if self.show_agent_logs and result.stderr_tail:
            logger.info("Agent stderr run_id=%s\n%s", run.id, result.stderr_tail)
        if result.status == "succeeded":
            return "succeeded", {"output": result.output}
        code = result.error_code
        if code == "output_too_large":
            code = "invalid_output"
        elif code not in ("timed_out", "invalid_output"):
            code = "adapter_failed"
        return ("timed_out" if code == "timed_out" else "failed"), {"code": code}
