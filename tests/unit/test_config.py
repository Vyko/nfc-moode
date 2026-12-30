from pathlib import Path

import pytest

from nfc_moode import config
from nfc_moode.config import Config, ConfigError, load_config


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def test_defaults_without_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "DEFAULT_PATH", tmp_path / "missing.toml")
    assert load_config() == Config()


def test_explicit_file_must_exist(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.toml")


def test_partial_override(tmp_path: Path) -> None:
    loaded = load_config(write(tmp_path, "[reader]\nmax_misses = 5\npoll_interval = 1\n"))
    assert loaded.reader.max_misses == 5
    assert loaded.reader.poll_interval == 1.0
    assert loaded.moode == Config().moode


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[reader", "config.toml"),
        ("[nope]\n", "unknown setting 'nope'"),
        ("[reader]\nfoo = 1\n", "unknown setting 'reader.foo'"),
        ("reader = 1\n", "must be a section"),
        ("[reader]\nmax_misses = 1.5\n", "must be an integer"),
        ("[reader]\npoll_interval = 'x'\n", "must be a number"),
        ("[reader]\npoll_interval = 0\n", "must be positive"),
        ("[moode]\nurl = 3\n", "must be a string"),
        ("[log]\nlevel = 'LOUD'\n", "log.level"),
    ],
)
def test_invalid(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, text))


def test_example_file_matches_the_defaults() -> None:
    example = Path(__file__).parents[2] / "packaging" / "config.toml"
    assert load_config(example) == Config()
