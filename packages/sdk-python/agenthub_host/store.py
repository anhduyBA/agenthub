"""Local state: the paired device, its token and the journal of runs already taken."""

import json
import os
import sqlite3
import time
from contextlib import suppress
from pathlib import Path
from threading import Lock

import keyring
from keyring.errors import KeyringError

SERVICE = "agenthub-host"
JOURNAL_DAYS = 30


class StoreError(RuntimeError):
    pass


def default_home() -> Path:
    return Path(os.getenv("AGENTHUB_HOME") or Path.home() / ".agenthub")


def _write_private(path: Path, text: str) -> None:
    """Replace the file atomically. On POSIX it is 0600 from creation; Windows keeps
    the permissions of the containing folder."""
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with open(descriptor, "w", encoding="utf8") as file:
        file.write(text)
    os.replace(temporary, path)


class DeviceStore:
    def __init__(self, home: Path):
        self.home = home
        self._device = home / "device.json"
        self._token = home / "device.token"

    def prepare(self, use_file: bool) -> None:
        """Fail before a one-use pairing code is spent if the token cannot be stored."""
        try:
            self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError as exc:
            raise StoreError(f"cannot create {self.home}: {exc.strerror}") from None
        if use_file:
            return
        try:
            keyring.set_password(SERVICE, "probe", "ok")
            stored = keyring.get_password(SERVICE, "probe")
            keyring.delete_password(SERVICE, "probe")
        except KeyringError:
            stored = None
        if stored != "ok":
            raise StoreError(
                "no OS key store is available here. Use --token-file to keep the "
                f"device token in {self._token} instead"
            )

    def save(self, server: str, host_id: str, token: str, use_file: bool) -> None:
        try:
            if use_file:
                _write_private(self._token, token)
            else:
                keyring.set_password(SERVICE, host_id, token)
                self._token.unlink(missing_ok=True)
            device = {"server": server, "host_id": host_id, "token_file": use_file}
            _write_private(self._device, json.dumps(device))
        except (OSError, KeyringError) as exc:
            raise StoreError(
                f"cannot store the device token: {type(exc).__name__}. "
                "Revoke this device in the console and pair again"
            ) from None

    def forget_token(self) -> None:
        """Drop the key store entry of the previous device once a new one is paired."""
        with suppress(OSError, ValueError, KeyError, TypeError, KeyringError):
            device = json.loads(self._device.read_text(encoding="utf8"))
            if not device["token_file"]:
                keyring.delete_password(SERVICE, device["host_id"])

    def load(self) -> tuple[str, str, str]:
        """Return (server, host_id, token)."""
        try:
            device = json.loads(self._device.read_text(encoding="utf8"))
            if device["token_file"]:
                token = self._token.read_text(encoding="utf8")
            else:
                token = keyring.get_password(SERVICE, device["host_id"])
            if not token:
                raise KeyError
            return device["server"], device["host_id"], token
        except (OSError, ValueError, KeyError, TypeError, KeyringError):
            raise StoreError(
                f"this machine is not paired ({self.home}). "
                "Run: agenthub host login --server URL --code CODE"
            ) from None


class RunJournal:
    """Durable run_id record. A claimed run is never started again, even after a crash."""

    def __init__(self, home: Path):
        self._lock = Lock()
        try:
            self._db = sqlite3.connect(home / "runs.sqlite3", check_same_thread=False)
            with self._db:
                self._db.execute(
                    "CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, "
                    "state TEXT NOT NULL, updated_at REAL NOT NULL)"
                )
                self._db.execute(
                    "UPDATE runs SET state = 'interrupted' "
                    "WHERE state IN ('accepted', 'running')"
                )
                self._db.execute(
                    "DELETE FROM runs WHERE updated_at < ?",
                    (time.time() - JOURNAL_DAYS * 86400,),
                )
        except sqlite3.Error as exc:
            raise StoreError(f"cannot open the run journal: {exc}") from None

    def claim(self, run_id: str) -> bool:
        """Record the run on disk. False if this machine already took it once."""
        with self._lock, self._db:
            done = self._db.execute(
                "INSERT OR IGNORE INTO runs VALUES (?, 'accepted', ?)",
                (run_id, time.time()),
            )
            return done.rowcount == 1

    def update(self, run_id: str, state: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "UPDATE runs SET state = ?, updated_at = ? WHERE run_id = ?",
                (state, time.time(), run_id),
            )

    def state(self, run_id: str) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT state FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        return row[0] if row else None

    def close(self) -> None:
        with self._lock:
            self._db.close()
