"""`agenthub host login` pairs this machine, `agenthub host serve` keeps it online."""

import argparse
import logging
import os
import platform
import signal
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from .config import ConfigError, load_config
from .host import HEARTBEAT_SECONDS, Host, HostStopped
from .store import DeviceStore, RunJournal, StoreError, default_home

logger = logging.getLogger("agenthub.host")


class CommandError(RuntimeError):
    pass


def server_url(value: str) -> str:
    try:
        url = urlsplit(value)
        valid = (
            url.scheme in ("http", "https")
            and bool(url.hostname)
            and "@" not in url.netloc
            and url.path in ("", "/")
            and not (url.query or url.fragment)
            and url.port != 0  # Reading a malformed port raises ValueError.
        )
    except ValueError:
        valid = False
    if not valid:
        raise argparse.ArgumentTypeError("expected https://host[:port]")
    if url.scheme == "http" and url.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise argparse.ArgumentTypeError("a remote server must use https")
    return f"{url.scheme}://{url.netloc}"


def login(args: argparse.Namespace) -> None:
    store = DeviceStore(args.home)
    store.prepare(args.token_file)
    try:
        code = args.code or input("Pairing code: ").strip()
    except EOFError:
        code = ""
    if not code:
        raise CommandError("a pairing code is required: --code CODE")
    try:
        response = httpx.post(
            args.server + "/v1/hosts/pair",
            headers={"Idempotency-Key": str(uuid4())},
            json={"pairing_code": code, "name": args.name},
            timeout=15,
        )
    except httpx.HTTPError as exc:
        raise CommandError(f"cannot reach the server: {type(exc).__name__}") from None
    if response.status_code == 401:
        raise CommandError("the pairing code is wrong or expired. Create a new one")
    if response.status_code == 409:
        raise CommandError("the pairing code was already used. Create a new one")
    if not response.is_success:
        raise CommandError(f"pairing failed: HTTP {response.status_code}")
    try:
        device = response.json()
        host_id, token = device["host_id"], device["device_token"]
    except (ValueError, KeyError, TypeError):
        raise CommandError("the server sent an unexpected answer") from None
    store.forget_token()
    store.save(args.server, host_id, token, args.token_file)
    print(f"Paired host_id={host_id} name={args.name}")
    if args.token_file:
        print(f"The device token is a plain file in {args.home}. Keep it private.")


def serve(args: argparse.Namespace) -> None:
    config = load_config(args.config)
    server, host_id, token = DeviceStore(args.home).load()
    for agent in config.agents.values():
        print(f"{agent.name} {agent.digest}", flush=True)
        missing = [name for name in agent.env if name not in os.environ]
        if missing:
            logger.info("%s: not set: %s", agent.name, ", ".join(missing))
    journal = RunJournal(args.home)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        Host(
            server,
            host_id,
            token,
            config,
            journal,
            heartbeat_seconds=float(os.getenv("HEARTBEAT_SECONDS", HEARTBEAT_SECONDS)),
            show_agent_logs=args.show_agent_logs,
        ).serve()
    except KeyboardInterrupt:
        logger.info("Stopped. Unfinished runs are interrupted and not charged")
    finally:
        journal.close()


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="agenthub")
    host = root.add_subparsers(dest="group", required=True).add_parser(
        "host", help="serve your agents from this machine"
    )
    commands = host.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--home",
        type=Path,
        default=default_home(),
        help="local state folder (default: AGENTHUB_HOME or ~/.agenthub)",
    )

    pair = commands.add_parser("login", parents=[shared], help="pair this machine")
    pair.add_argument("--server", required=True, type=server_url)
    pair.add_argument("--code", help="one-use code from the developer console")
    pair.add_argument("--name", default=platform.node() or "developer host")
    pair.add_argument(
        "--token-file",
        action="store_true",
        help="keep the device token in a private file, for machines without a key store",
    )
    pair.set_defaults(action=login)

    run = commands.add_parser("serve", parents=[shared], help="stay online, take runs")
    run.add_argument("--config", type=Path, default=Path("agenthub.host.toml"))
    run.add_argument(
        "--show-agent-logs",
        action="store_true",
        help="print the end of each agent's stderr; it may contain task data",
    )
    run.set_defaults(action=serve)
    return root


def main() -> int:
    args = parser().parse_args()
    if hasattr(sys.stdout, "reconfigure"):  # Old Windows code pages, any device name.
        sys.stdout.reconfigure(errors="replace")
    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s"
    )
    logging.getLogger("agenthub").setLevel(logging.INFO)
    # It prints a traceback for every lost network; the host logs that in one line.
    logging.getLogger("websockets").setLevel(logging.CRITICAL)
    try:
        args.action(args)
    except (CommandError, ConfigError, StoreError, HostStopped) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
