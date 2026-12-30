"""Settings, read from a TOML file on top of working defaults."""

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

DEFAULT_PATH = Path("/etc/nfc-moode/config.toml")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


class ConfigError(Exception):
    """The configuration file is invalid."""


@dataclass(frozen=True)
class ReaderConfig:
    name: str = "ACR122"
    poll_interval: float = 0.3
    max_misses: int = 3
    retry_interval: float = 3.0


@dataclass(frozen=True)
class MoodeConfig:
    url: str = "http://localhost/command/"
    music_root: str = "/var/lib/mpd/music"
    mpd_host: str = "localhost"
    mpd_port: int = 6600
    timeout: float = 5.0
    poll_interval: float = 1.0


@dataclass(frozen=True)
class SoloistConfig:
    binary: str = "/usr/local/bin/soloist"
    data_dir: str = "/var/local/www/soloist_data"
    command_timeout: float = 10.0
    start_timeout: float = 5.0
    release_timeout: float = 3.0
    poll_interval: float = 2.0
    end_margin: float = 3.0


@dataclass(frozen=True)
class LogConfig:
    level: str = "INFO"


@dataclass(frozen=True)
class Config:
    reader: ReaderConfig = field(default_factory=ReaderConfig)
    moode: MoodeConfig = field(default_factory=MoodeConfig)
    soloist: SoloistConfig = field(default_factory=SoloistConfig)
    log: LogConfig = field(default_factory=LogConfig)


def load_config(path: Path | None = None) -> Config:
    """Load a file; only the default path is allowed to be missing."""
    target = path or DEFAULT_PATH
    try:
        data = tomllib.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if path is None:
            return Config()
        raise ConfigError(f"{target}: file not found") from None
    except (OSError, ValueError) as err:
        raise ConfigError(f"{target}: {err}") from err
    try:
        config = _build(Config, data, "")
    except ConfigError as err:
        raise ConfigError(f"{target}: {err}") from None
    if config.log.level not in LOG_LEVELS:
        raise ConfigError(f"{target}: log.level must be one of {', '.join(LOG_LEVELS)}")
    return config


def _build[T](cls: type[T], data: Mapping[str, Any], prefix: str) -> T:
    defaults = cls()
    known = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    values: dict[str, Any] = {}
    for key, value in data.items():
        if key not in known:
            raise ConfigError(f"unknown setting '{prefix}{key}'")
        values[key] = _convert(value, getattr(defaults, key), f"{prefix}{key}")
    return cls(**values)


def _convert(value: Any, default: Any, name: str) -> Any:
    if is_dataclass(default):
        if not isinstance(value, dict):
            raise ConfigError(f"'{name}' must be a section")
        return _build(type(default), value, f"{name}.")
    if isinstance(default, str):
        if not isinstance(value, str):
            raise ConfigError(f"'{name}' must be a string")
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"'{name}' must be a number")
    if isinstance(default, int) and not isinstance(value, int):
        raise ConfigError(f"'{name}' must be an integer")
    if value <= 0:
        raise ConfigError(f"'{name}' must be positive")
    return type(default)(value)
