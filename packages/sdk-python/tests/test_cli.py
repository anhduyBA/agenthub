"""Commands, local configuration and stored credentials."""

import json
import os
import shutil
import sys
from pathlib import Path

import httpx
import keyring
import pytest
from keyring.backend import KeyringBackend
from keyring.backends.fail import Keyring as NoKeyring
from keyring.errors import PasswordDeleteError

from agenthub_host import cli
from agenthub_host.config import ConfigError, load_config
from agenthub_host.store import DeviceStore, RunJournal, StoreError

EXAMPLES = Path(__file__).resolve().parents[3] / "agents" / "examples"
SERVER = "https://hub.example.org"


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        self.values = {}

    def get_password(self, service, username):
        return self.values.get((service, username))

    def set_password(self, service, username, password):
        self.values[service, username] = password

    def delete_password(self, service, username):
        if self.values.pop((service, username), None) is None:
            raise PasswordDeleteError


@pytest.fixture
def keys():
    previous = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend
    keyring.set_keyring(previous)


@pytest.fixture
def server(monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        body = {"host_id": f"host-{len(calls)}", "device_token": f"token-{len(calls)}"}
        return httpx.Response(post.status, json=body if post.status == 201 else {})

    post.status = 201
    post.calls = calls
    monkeypatch.setattr(cli.httpx, "post", post)
    return post


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["agenthub", "host", *map(str, args)])
    return cli.main()


def test_login_keeps_the_token_in_the_key_store(monkeypatch, keys, server, tmp_path):
    args = ("login", "--server", SERVER + "/", "--code", "ABCDE-FGHJK")
    assert run(monkeypatch, *args, "--home", tmp_path, "--name", "Laptop") == 0
    url, request = server.calls[0]
    assert url == SERVER + "/v1/hosts/pair"
    assert request["json"] == {"pairing_code": "ABCDE-FGHJK", "name": "Laptop"}
    assert DeviceStore(tmp_path).load() == (SERVER, "host-1", "token-1")
    assert not any(b"token-1" in p.read_bytes() for p in tmp_path.iterdir())
    assert list(keys.values) == [("agenthub-host", "host-1")]

    assert run(monkeypatch, *args, "--home", tmp_path) == 0  # Pairing again.
    assert keys.values == {("agenthub-host", "host-2"): "token-2"}


def test_login_without_key_store_does_not_spend_the_code(
    monkeypatch, keys, server, tmp_path, capsys
):
    keyring.set_keyring(NoKeyring())
    args = ("login", "--server", SERVER, "--code", "X", "--home", tmp_path / "state")
    assert run(monkeypatch, *args) == 1
    assert "--token-file" in capsys.readouterr().err
    assert server.calls == []

    assert run(monkeypatch, *args, "--token-file") == 0
    assert DeviceStore(tmp_path / "state").load() == (SERVER, "host-1", "token-1")
    if os.name == "posix":
        mode = (tmp_path / "state" / "device.token").stat().st_mode
        assert mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "status,text", [(401, "expired"), (409, "already used"), (500, "HTTP 500")]
)
def test_login_failures(monkeypatch, keys, server, tmp_path, capsys, status, text):
    server.status = status
    args = ("login", "--server", SERVER, "--code", "X", "--home", tmp_path)
    assert run(monkeypatch, *args) == 1
    assert text in capsys.readouterr().err
    with pytest.raises(StoreError):
        DeviceStore(tmp_path).load()


@pytest.mark.parametrize(
    "url",
    [
        "http://hub.example.org",
        "ftp://hub.example.org",
        "hub.example.org",
        "https://user:pass@hub.example.org",
        "https://hub.example.org/v1",
        "https://hub.example.org:bad",
    ],
)
def test_bad_server(monkeypatch, tmp_path, url):
    with pytest.raises(SystemExit):
        run(monkeypatch, "login", "--server", url, "--home", tmp_path)


def test_serve_explains_missing_setup(monkeypatch, tmp_path, capsys):
    args = ("serve", "--home", tmp_path)
    assert run(monkeypatch, *args, "--config", tmp_path / "none.toml") == 1
    assert "cannot read" in capsys.readouterr().err
    config = EXAMPLES / "agenthub.host.toml"
    assert run(monkeypatch, *args, "--config", config) == 1
    assert "agenthub host login" in capsys.readouterr().err


def test_example_config(tmp_path):
    config = load_config(EXAMPLES / "agenthub.host.toml")
    assert [a.name for a in config.agents.values()] == [
        "invoice-reader@0.1.0",
        "support-reply@0.1.0",
    ]
    agent = next(iter(config.agents.values()))
    assert agent.command[0] == sys.executable and agent.folder == EXAMPLES
    assert agent.environment({"AGENTHUB_MODEL": "m", "HOME": "x"}) == {
        "AGENTHUB_MODEL": "m"
    }


AGENT = '[[agents]]\nmanifest = "agenthub.yaml"\ncommand = ["python", "x.py"]\n'


@pytest.mark.parametrize(
    "text,reason",
    [
        ("", "at least one"),
        ("agents = [", "not valid TOML"),
        ("max_parallel_tasks = 0\n" + AGENT, "positive integer"),
        ("typo = 1\n" + AGENT, "unknown setting typo"),
        (AGENT.replace('["python", "x.py"]', '"python x.py"'), "must be a list"),
        (AGENT.replace('["python", "x.py"]', "[]"), "command is empty"),
        (AGENT.replace("agenthub.yaml", "missing.yaml"), "missing.yaml"),
        (AGENT + 'dir = "missing"\n', "not a folder"),
        (AGENT + AGENT, "listed twice"),
    ],
)
def test_bad_config(tmp_path, text, reason):
    shutil.copy(EXAMPLES / "invoice-extractor" / "agenthub.yaml", tmp_path)
    path = tmp_path / "agenthub.host.toml"
    path.write_text(text, encoding="utf8")
    with pytest.raises(ConfigError, match=reason):
        load_config(path)


def test_journal_survives_a_crash(tmp_path):
    first = RunJournal(tmp_path)
    assert first.claim("run-1") and not first.claim("run-1")
    first.update("run-1", "running")
    first.close()
    second = RunJournal(tmp_path)
    assert not second.claim("run-1")
    assert second.state("run-1") == "interrupted"
    with second._db:
        second._db.execute("UPDATE runs SET updated_at = 0")
    second.close()
    assert RunJournal(tmp_path).state("run-1") is None  # Pruned after 30 days.


def test_corrupt_device_file(tmp_path):
    (tmp_path / "device.json").write_text(json.dumps(["x"]), encoding="utf8")
    with pytest.raises(StoreError):
        DeviceStore(tmp_path).load()
