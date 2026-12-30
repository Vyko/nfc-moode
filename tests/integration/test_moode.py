import time
from pathlib import Path

import pytest
from stack import Stack, wait_until

from nfc_moode.players import PlayerError


def tick_until_ended(stack: Stack) -> None:
    def ended() -> bool:
        stack.players["file"].tick()
        return stack.state != "playing"

    wait_until(ended)
    time.sleep(0.2)
    stack.players["file"].tick()


def test_end_of_file_does_not_play_the_next_song(stack: Stack) -> None:
    stack.mpc("add", "short.wav")
    stack.mpc("add", "other.wav")
    stack.players["file"].play("short.wav")
    assert (stack.state, stack.file, stack.single) == ("playing", "short.wav", "once")
    tick_until_ended(stack)
    assert (stack.state, stack.file, stack.single) == ("paused", "other.wav", "off")

    stack.players["file"].pause()
    stack.players["file"].resume("short.wav")
    assert (stack.state, stack.file) == ("playing", "short.wav")


@pytest.mark.parametrize("previous", ["off", "on"])
def test_end_of_the_last_file(stack: Stack, previous: str) -> None:
    stack.mpc("single", previous)
    stack.players["file"].play("short.wav")
    tick_until_ended(stack)
    assert (stack.state, stack.single) == ("stopped", previous)
    stack.players["file"].resume("short.wav")
    assert (stack.state, stack.file) == ("playing", "short.wav")


def test_pause_and_resume(stack: Stack) -> None:
    player = stack.players["file"]
    player.play("long.wav")
    stack.mpc("seek", "30")
    player.pause()
    assert (stack.state, stack.single) == ("paused", "off")
    player.resume("long.wav")
    assert (stack.state, stack.single) == ("playing", "once")
    assert stack.mpc("status", "%currenttime%") in ("0:30", "0:31")


def test_song_started_from_moode_is_left_alone(stack: Stack) -> None:
    stack.players["file"].play("long.wav")
    stack.play_item("other.wav")
    time.sleep(0.2)
    stack.players["file"].tick()
    assert (stack.state, stack.file, stack.single) == ("playing", "other.wav", "off")


def test_radio(stack: Stack) -> None:
    stack.players["radio"].play("Fluid")
    assert stack.file.endswith("/stream.wav")
    assert (stack.state, stack.single) == ("playing", "off")


def test_missing_file_keeps_the_sound(stack: Stack) -> None:
    stack.players["file"].play("long.wav")
    with pytest.raises(PlayerError, match="not found"):
        stack.players["file"].play("missing.wav")
    assert (stack.state, stack.file) == ("playing", "long.wav")


def test_file_unknown_to_mpd(stack: Stack) -> None:
    (Path(stack.config.moode.music_root) / "new.wav").write_bytes(b"")
    with pytest.raises(PlayerError, match="up to date"):
        stack.players["file"].play("new.wav")
