"""Characterization of the original script, kept as the behaviour reference."""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from tagdata import Memory, text_record, tlv

SCRIPT = Path(__file__).parents[2] / "legacy" / "nfc_moode.py"
A = {"type": "file", "value": "a.mp3"}
B = {"type": "radio", "value": "Fluid"}


@pytest.fixture
def legacy() -> ModuleType:
    spec = importlib.util.spec_from_file_location("legacy_nfc_moode", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_decodes_short_and_long_text(legacy: ModuleType) -> None:
    for text in ("héllo", "x" * 400):
        assert legacy.read_text(Memory(tlv(text_record(text)))) == text


def test_blank_tag_has_no_text(legacy: ModuleType) -> None:
    assert legacy.read_text(Memory(b"")) is None


def test_parse_tag_accepts_curly_quotes(legacy: ModuleType) -> None:
    assert legacy.parse_tag("{“type”: “file”, “value”: “a.mp3”}") == ("file", "a.mp3")


@pytest.mark.parametrize("text", ["", "nope", "[]", '{"type": "x", "value": "y"}'])
def test_parse_tag_rejects(legacy: ModuleType, text: str) -> None:
    with pytest.raises(legacy.PlayError):
        legacy.parse_tag(text)


def test_spotify_uri(legacy: ModuleType) -> None:
    link = "https://open.spotify.com/intl-fr/track/566U7bjbnK0I3RxObVVpA9?si=abc"
    assert legacy.spotify_uri(link) == "spotify:track:566U7bjbnK0I3RxObVVpA9"


class StopLoop(Exception):
    pass


def run_loop(
    legacy: ModuleType, monkeypatch: pytest.MonkeyPatch, script: list[dict[str, str] | str | None]
) -> list[str]:
    """Run the original loop, one script entry per poll, and return the player calls."""
    calls: list[str] = []
    polls = iter(script)
    current: dict[str, Any] = {}

    class Connection:
        def connect(self) -> None:
            if current["tag"] is None:
                raise OSError("no card")

        def disconnect(self) -> None:
            pass

        def transmit(self, cmd: list[int]) -> tuple[list[int], int, int]:
            tag = current["tag"]
            text = tag if isinstance(tag, str) else json.dumps(tag)
            if cmd[1] == 0xCA:
                return [*text.encode()[:40]], 0x90, 0
            return [*Memory(tlv(text_record(text)))(cmd[3])], 0x90, 0

    def advance(_seconds: float) -> None:
        try:
            current["tag"] = next(polls)
        except StopIteration:
            raise StopLoop from None

    def player(kind: str) -> SimpleNamespace:
        return SimpleNamespace(
            play=lambda value: calls.append(f"{kind}.play"),
            resume=lambda value: calls.append(f"{kind}.resume"),
            pause=lambda: calls.append(f"{kind}.pause"),
            tick=lambda: None,
        )

    smartcard = ModuleType("smartcard")
    system = ModuleType("smartcard.System")
    system.readers = lambda: [SimpleNamespace(createConnection=Connection)]  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "smartcard", smartcard)
    monkeypatch.setitem(sys.modules, "smartcard.System", system)
    monkeypatch.setattr(legacy, "PLAYERS", {k: player(k) for k in ("file", "radio", "spotify")})
    monkeypatch.setattr(legacy.time, "sleep", advance)
    advance(0)
    with pytest.raises(StopLoop):
        legacy.main()
    return calls


def test_place_remove_and_replace(legacy: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = run_loop(legacy, monkeypatch, [A, None, None, None, A])
    assert calls == ["file.play", "file.pause", "file.resume"]


def test_two_misses_are_ignored(legacy: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_loop(legacy, monkeypatch, [A, None, None, A]) == ["file.play"]


def test_other_tag_plays(legacy: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_loop(legacy, monkeypatch, [A, B]) == ["file.play", "radio.play"]


def test_invalid_tag_keeps_sound(legacy: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = run_loop(legacy, monkeypatch, [A, "nope", None, None, None])
    assert calls == ["file.play"]
