from datetime import date
from pathlib import Path

import pytest

from nfc_moode import doctor
from nfc_moode.config import SoloistConfig
from nfc_moode.doctor import Level, Result

VERSION = "soloist 1.3.10.31 build 1793361706 (20261030) (g19412df6ea) (linux/arm64)"


@pytest.fixture
def modules(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(doctor, "PROC_MODULES", tmp_path / "modules")
    monkeypatch.setattr(doctor, "MODPROBE_DIRS", (tmp_path,))
    return tmp_path


def test_modules(modules: Path) -> None:
    assert doctor.check_modules().level is Level.ERROR
    packaged = Path(__file__).parents[2] / "packaging" / "modprobe.conf"
    (modules / "nfc-moode.conf").write_text(packaged.read_text())
    assert doctor.check_modules().level is Level.OK
    (modules / "modules").write_text("pn533_usb 20480 0 - Live 0x0\npn533 40960 1\n")
    assert "loaded" in doctor.check_modules().detail


def soloist(tmp_path: Path, code: int) -> SoloistConfig:
    binary = tmp_path / "soloist"
    binary.write_text(
        f'#!/bin/sh\n[ "$1" = --version ] && echo "{VERSION}" && exit 0\nexit {code}\n'
    )
    binary.chmod(0o755)
    return SoloistConfig(binary=str(binary))


@pytest.mark.parametrize(
    ("code", "today", "level", "detail"),
    [
        (0, date(2027, 1, 27), Level.OK, "expires on 2027-01-28"),
        (0, date(2027, 1, 28), Level.WARNING, "expired"),
        (2, date(2026, 12, 1), Level.WARNING, "not running"),
        (3, date(2026, 12, 1), Level.WARNING, "not connected"),
    ],
)
def test_soloist(tmp_path: Path, code: int, today: date, level: Level, detail: str) -> None:
    result = doctor.check_soloist(soloist(tmp_path, code), today)
    assert result.level is level
    assert detail in result.detail


def test_soloist_missing(tmp_path: Path) -> None:
    result = doctor.check_soloist(SoloistConfig(binary=str(tmp_path / "none")))
    assert result.level is Level.WARNING and result.fix


def test_moode_down() -> None:
    assert doctor.check_moode("http://127.0.0.1:1/command/").level is Level.ERROR


def test_report(capsys: pytest.CaptureFixture[str]) -> None:
    ok = Result(Level.OK, "a", "fine")
    warning = Result(Level.WARNING, "b", "optional", "do this")
    error = Result(Level.ERROR, "c", "broken", "do that")
    assert doctor.report(iter([ok, warning])) == 0
    assert doctor.report(iter([ok, error])) == 1
    assert "-> do that" in capsys.readouterr().out
