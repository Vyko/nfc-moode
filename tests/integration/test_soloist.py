import time

import pytest
from soloist_model import ALBUM_TRACKS, SIMILAR
from stack import Stack, wait_until

from nfc_moode.players import PlayerError

TRACK = "https://open.spotify.com/track/566U7bjbnK0I3RxObVVpA9"
TRACK_URI = "spotify:track:566U7bjbnK0I3RxObVVpA9"
ALBUM = "https://open.spotify.com/album/6aVh29cSNxXPvQwn5YhqGZ"


def test_track_is_stopped_at_its_end(stack: Stack) -> None:
    stack.start_soloist(duration=2)
    player = stack.players["spotify"]
    player.play(TRACK)
    assert stack.soloist.uri == TRACK_URI
    assert stack.soloist.remote_plays == []

    def paused() -> bool:
        player.tick()
        return stack.soloist.status == "paused"

    wait_until(paused)
    assert stack.soloist.uri == SIMILAR
    player.pause()
    player.resume(TRACK)
    assert (stack.soloist.status, stack.soloist.uri) == ("playing", TRACK_URI)


def test_track_changed_from_the_phone(stack: Stack) -> None:
    stack.start_soloist(duration=60)
    player = stack.players["spotify"]
    player.play(TRACK)
    player.tick()
    stack.remote_start(SIMILAR)
    time.sleep(0.4)
    player.tick()
    assert (stack.soloist.status, stack.soloist.uri) == ("playing", SIMILAR)


def test_album_goes_on(stack: Stack) -> None:
    stack.start_soloist(duration=1.5)
    stack.players["spotify"].play(ALBUM)
    end = time.monotonic() + 2
    while time.monotonic() < end:
        stack.players["spotify"].tick()
    assert (stack.soloist.status, stack.soloist.uri) == ("playing", ALBUM_TRACKS[1])


def test_switching_between_mpd_and_spotify(stack: Stack) -> None:
    stack.start_soloist(duration=60)
    stack.players["file"].play("long.wav")
    stack.players["spotify"].play(TRACK)
    assert (stack.state, stack.single, stack.soloist.status) == ("stopped", "off", "playing")
    stack.players["file"].play("long.wav")
    assert stack.state == "playing"
    assert not stack.soloist.active


def test_soloist_stopped(stack: Stack) -> None:
    stack.players["file"].play("long.wav")
    with pytest.raises(PlayerError, match="not running"):
        stack.players["spotify"].play(TRACK)
    assert stack.state == "playing"
