"""Which agents this machine serves and how to start them.

The command always comes from this local file, never from the manifest or the relay.
"""

import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

try:
    from agenthub_review import InvalidManifest, load_manifest
except ModuleNotFoundError as exc:
    raise SystemExit(
        "agenthub-review is missing. From the repository root run: "
        "python -m pip install ./services/review ./packages/sdk-python"
    ) from exc


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class AgentConfig:
    name: str
    digest: str
    command: tuple[str, ...]
    folder: Path
    env: tuple[str, ...]
    timeout_seconds: int
    max_concurrent_runs: int

    def environment(self, source: Mapping[str, str]) -> dict[str, str]:
        return {name: source[name] for name in self.env if name in source}


@dataclass(frozen=True)
class HostConfig:
    agents: dict[str, AgentConfig]  # By digest.
    max_parallel_tasks: int = 1


def _strings(value: object, what: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise ConfigError(f"{what} must be a list of non-empty strings")
    return tuple(value)


def _known(table: dict, allowed: set[str], where: str) -> None:
    if unknown := sorted(table.keys() - allowed):
        raise ConfigError(f"{where}: unknown setting {', '.join(unknown)}")


def _agent(table: object, base: Path, where: str) -> AgentConfig:
    if not isinstance(table, dict):
        raise ConfigError(f"{where} must be a table")
    _known(table, {"manifest", "command", "dir", "env"}, where)
    if not isinstance(table.get("manifest"), str):
        raise ConfigError(f"{where}: manifest is required")
    try:
        manifest, digest = load_manifest(base / table["manifest"])
    except InvalidManifest as exc:
        raise ConfigError(f"{where}: {table['manifest']}: {exc}") from None
    command = _strings(table.get("command"), f"{where}: command")
    if not command:
        raise ConfigError(f"{where}: command is empty")
    if command[0] == "python":
        # The interpreter that has the agent's packages is the one running the host.
        command = (sys.executable, *command[1:])
    folder = table.get("dir", ".")
    if not isinstance(folder, str) or not (base / folder).is_dir():
        raise ConfigError(f"{where}: dir is not a folder")
    metadata, execution = manifest["metadata"], manifest["spec"]["execution"]
    return AgentConfig(
        name=f"{metadata['slug']}@{metadata['version']}",
        digest=digest,
        command=command,
        folder=(base / folder).resolve(),
        env=_strings(table.get("env", []), f"{where}: env"),
        timeout_seconds=execution["timeoutSeconds"],
        max_concurrent_runs=execution["maxConcurrentRuns"],
    )


def load_config(path: Path) -> HostConfig:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf8"))
    except OSError:
        raise ConfigError(f"cannot read {path}") from None
    except ValueError as exc:
        raise ConfigError(f"{path} is not valid TOML: {exc}") from None
    _known(raw, {"max_parallel_tasks", "agents"}, str(path))
    parallel = raw.get("max_parallel_tasks", 1)
    if type(parallel) is not int or parallel < 1:
        raise ConfigError("max_parallel_tasks must be a positive integer")
    tables = raw.get("agents")
    if not isinstance(tables, list) or not tables:
        raise ConfigError(f"{path} needs at least one [[agents]] entry")
    agents: dict[str, AgentConfig] = {}
    for number, table in enumerate(tables, 1):
        agent = _agent(table, path.resolve().parent, f"agents[{number}]")
        if agent.digest in agents:
            raise ConfigError(f"agents[{number}]: {agent.name} is listed twice")
        agents[agent.digest] = agent
    return HostConfig(agents, parallel)
