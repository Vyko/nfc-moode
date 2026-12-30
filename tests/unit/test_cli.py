import json
from pathlib import Path

import pytest
from fakes import FakeClock, FakeReader

from nfc_moode import cli


@pytest.fixture
def config_file(tmp_path: Path) -> str:
    path = tmp_path / "config.toml"
    path.write_text(f'[moode]\nmusic_root = "{tmp_path}"\n')
    return str(path)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("nope", "invalid JSON"),
        (json.dumps({"type": "vinyl", "value": "x"}), "unknown type"),
        (json.dumps({"type": "file", "value": "x.mp3"}), "not found"),
    ],
)
def test_play_errors(
    config_file: str, capsys: pytest.CaptureFixture[str], content: str, message: str
) -> None:
    assert cli.main(["--config", config_file, "play", content]) == 1
    assert message in capsys.readouterr().err


def test_bad_configuration(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--config", str(tmp_path / "none.toml"), "doctor"]) == 2
    assert "not found" in capsys.readouterr().err


def test_read(capsys: pytest.CaptureFixture[str]) -> None:
    reader = FakeReader()
    reader.place("radio", "Fluid", uid="04ab")
    assert cli.read(reader, FakeClock(), 5) == 0
    out = capsys.readouterr().out
    assert "04ab" in out and "Fluid" in out


def test_read_invalid_content(capsys: pytest.CaptureFixture[str]) -> None:
    reader = FakeReader()
    reader.place_text("hello")
    assert cli.read(reader, FakeClock(), 5) == 1
    captured = capsys.readouterr()
    assert "hello" in captured.out and "invalid JSON" in captured.err


def test_read_timeout(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.read(FakeReader(), FakeClock(), 5) == 1
    assert "no tag found" in capsys.readouterr().err
