"""Every line of the behaviour table, then the known defects of the original script."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fakes import FakeClock, FakeMpd, FakeReader, fake_players
from soloist_model import ALBUM_TRACKS, SIMILAR, SoloistModel

from nfc_moode.config import Config, MoodeConfig
from nfc_moode.loop import Loop, State

TRACK = "spotify:track:566U7bjbnK0I3RxObVVpA9"
EPISODE = "spotify:episode:566U7bjbnK0I3RxObVVpA9"
ALBUM = "spotify:album:6aVh29cSNxXPvQwn5YhqGZ"


class Rig:
    def __init__(self, music_root: Path) -> None:
        for name in ("a.mp3", "b.mp3", "RADIO/Fluid.pls"):
            (music_root / name).parent.mkdir(exist_ok=True)
            (music_root / name).touch()
        config = Config(moode=MoodeConfig(music_root=str(music_root)))
        self.clock = FakeClock()
        self.reader = FakeReader()
        self.mpd = FakeMpd(config.moode, self.clock)
        self.soloist = SoloistModel(updated=self.clock.now)
        players = fake_players(config, self.clock, self.mpd, self.soloist)
        self.loop = Loop(self.reader, players, self.clock, config.reader)

    def run(self, seconds: float = 0.0) -> None:
        end = self.clock.now + seconds
        while True:
            self.clock.sleep(self.loop.step())
            self.mpd.advance()
            self.soloist.advance(self.clock.now)
            if self.clock.now >= end:
                return

    def remove(self) -> None:
        self.reader.remove()
        self.run(1.0)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


# --- Behaviour table ---


def test_placing_a_file_plays(rig: Rig) -> None:
    rig.reader.place("file", "a.mp3")
    rig.run()
    assert (rig.mpd.state, rig.mpd.file) == ("playing", "a.mp3")
    assert rig.loop.state is State.PLAYING


def test_placing_a_radio_plays(rig: Rig) -> None:
    rig.reader.place("radio", "Fluid")
    rig.run()
    assert (rig.mpd.state, rig.mpd.file) == ("playing", "http://stream/RADIO/Fluid.pls")
    assert rig.mpd.single == "off"


def test_placing_a_track_plays_on_soloist_and_not_on_the_phone(rig: Rig) -> None:
    rig.reader.place("spotify", TRACK)
    rig.run()
    assert (rig.soloist.status, rig.soloist.uri) == ("playing", TRACK)
    assert rig.soloist.remote_plays == []


@pytest.mark.parametrize(("kind", "value"), [("file", "a.mp3"), ("spotify", TRACK)])
def test_removal_pauses_after_three_misses(rig: Rig, kind: str, value: str) -> None:
    def status() -> str:
        return rig.mpd.state if kind == "file" else rig.soloist.status

    rig.reader.place(kind, value)
    rig.run(5)
    rig.reader.remove()
    rig.run()
    rig.run()
    assert status() == "playing"
    rig.run()
    assert status() == "paused"


def test_short_misreads_are_ignored(rig: Rig) -> None:
    rig.reader.place("file", "a.mp3")
    rig.run()
    tag = rig.reader.reading
    for _ in range(5):
        rig.reader.reading = None
        rig.run()
        rig.run()
        rig.reader.reading = tag
        rig.run()
        assert rig.mpd.state == "playing"


def test_file_resumes_where_it_was(rig: Rig) -> None:
    rig.reader.place("file", "a.mp3")
    rig.run(20)
    rig.remove()
    paused_at = rig.mpd.elapsed
    rig.clock.sleep(500)
    rig.reader.place("file", "a.mp3", uid="another tag with the same content")
    rig.run()
    assert rig.mpd.state == "playing"
    assert rig.mpd.elapsed == pytest.approx(paused_at, abs=0.5)
    assert rig.mpd.single == "once"


@pytest.mark.parametrize("uri", [TRACK, ALBUM])
def test_spotify_resumes_where_it_was(rig: Rig, uri: str) -> None:
    rig.reader.place("spotify", uri)
    rig.run(20)
    rig.remove()
    paused_at = rig.soloist.position
    rig.clock.sleep(500)
    rig.reader.place("spotify", uri)
    rig.run()
    assert rig.soloist.status == "playing"
    assert rig.soloist.position == pytest.approx(paused_at, abs=0.5)


@pytest.mark.parametrize("queue", [["a.mp3"], ["a.mp3", "b.mp3"]])
def test_file_restarts_after_its_end(rig: Rig, queue: list[str]) -> None:
    rig.mpd.queue = queue
    rig.reader.place("file", "a.mp3")
    rig.run(70)
    rig.remove()
    rig.reader.place("file", "a.mp3")
    rig.run()
    assert (rig.mpd.state, rig.mpd.file) == ("playing", "a.mp3")
    assert rig.mpd.elapsed < 1


def test_track_restarts_after_its_end(rig: Rig) -> None:
    rig.reader.place("spotify", TRACK)
    rig.run(200)
    rig.remove()
    rig.reader.place("spotify", TRACK)
    rig.run()
    assert (rig.soloist.status, rig.soloist.uri) == ("playing", TRACK)
    assert rig.soloist.position < 1


def test_other_tag_replaces_the_sound(rig: Rig) -> None:
    rig.reader.place("file", "a.mp3")
    rig.run(5)
    rig.reader.place("file", "b.mp3")
    rig.run(5)
    assert (rig.mpd.state, rig.mpd.file) == ("playing", "b.mp3")
    rig.reader.place("spotify", TRACK)
    rig.run(5)
    assert (rig.mpd.state, rig.soloist.status) == ("stopped", "playing")
    rig.reader.place("radio", "Fluid")
    rig.run(5)
    assert rig.mpd.state == "playing"
    assert not rig.soloist.active


def test_file_end_does_not_play_the_next_song(rig: Rig) -> None:
    rig.mpd.queue = ["a.mp3", "b.mp3"]
    rig.reader.place("file", "a.mp3")
    rig.run(100)
    assert rig.mpd.state != "playing"


@pytest.mark.parametrize("uri", [TRACK, EPISODE])
def test_single_spotify_item_stops_at_its_end(rig: Rig, uri: str) -> None:
    rig.reader.place("spotify", uri)
    rig.run(179)
    assert rig.soloist.status == "playing"
    rig.run(4)
    assert rig.soloist.status == "paused"
    rig.run(300)
    assert rig.soloist.status == "paused"


def test_other_release_of_a_track_is_followed(rig: Rig) -> None:
    other = "spotify:track:OtherRelease0000000000"
    rig.soloist.substitutes = {TRACK: other}
    rig.reader.place("spotify", TRACK)
    rig.run(100)
    assert (rig.soloist.status, rig.soloist.uri) == ("playing", other)
    rig.run(90)
    assert rig.soloist.status == "paused"


def test_album_plays_entirely(rig: Rig) -> None:
    rig.reader.place("spotify", ALBUM)
    rig.run(400)
    assert (rig.soloist.status, rig.soloist.uri) == ("playing", ALBUM_TRACKS[2])


@pytest.mark.parametrize(
    ("place", "message"),
    [
        (lambda r: r.place_text("not json"), "invalid JSON"),
        (lambda r: r.place("vinyl", "x"), "unknown type 'vinyl'"),
        (lambda r: r.place_unreadable("empty tag"), "empty tag"),
        (lambda r: r.place("file", "missing.mp3"), "not found in the moOde library"),
        (lambda r: r.place("spotify", "https://example.com"), "unrecognized Spotify link"),
    ],
)
def test_bad_tag_is_logged_and_the_sound_goes_on(
    rig: Rig,
    caplog: pytest.LogCaptureFixture,
    place: Callable[[FakeReader], None],
    message: str,
) -> None:
    rig.reader.place("file", "a.mp3")
    rig.run(5)
    place(rig.reader)
    rig.run(5)
    assert caplog.text.count(message) == 1
    assert (rig.mpd.state, rig.mpd.file) == ("playing", "a.mp3")
    rig.remove()
    assert rig.mpd.state == "playing"


def test_unreadable_memory_is_logged_and_the_sound_goes_on(
    rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig.reader.place("file", "a.mp3")
    rig.run(5)
    rig.reader.memory_readable = False
    rig.reader.place("file", "b.mp3")
    rig.run(10)
    assert caplog.text.count("unreadable tag") == 1
    assert rig.mpd.file == "a.mp3"
    assert rig.mpd.state == "playing"


def test_track_still_stops_at_its_end_under_an_invalid_tag(rig: Rig) -> None:
    rig.reader.place("spotify", TRACK)
    rig.run(5)
    rig.reader.place_text("not json")
    rig.run(200)
    assert rig.soloist.status == "paused"


def test_without_soloist_the_rest_works(rig: Rig, caplog: pytest.LogCaptureFixture) -> None:
    rig.soloist.running = False
    rig.reader.place("file", "a.mp3")
    rig.run(5)
    rig.reader.place("spotify", TRACK)
    rig.run(5)
    assert "Soloist" in caplog.text
    assert (rig.mpd.state, rig.mpd.file) == ("playing", "a.mp3")
    rig.reader.place("radio", "Fluid")
    rig.run()
    assert rig.mpd.file == "http://stream/RADIO/Fluid.pls"


def test_soloist_failure_during_playback_is_logged_once(
    rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig.reader.place("spotify", TRACK)
    rig.run(5)
    rig.soloist.running = False
    rig.run(60)
    assert caplog.text.count("Soloist error 2") == 1


# --- Known defects ---


def test_reader_unplugged_then_plugged_again(rig: Rig, caplog: pytest.LogCaptureFixture) -> None:
    rig.reader.place("file", "a.mp3")
    rig.run(5)
    rig.reader.plugged = False
    rig.run(30)
    assert rig.loop.state is State.NO_READER
    assert rig.mpd.state == "paused"
    assert caplog.text.count("no NFC reader found") == 1
    rig.reader.plugged = True
    rig.run()
    assert (rig.mpd.state, rig.mpd.file) == ("playing", "a.mp3")


def test_track_changed_from_the_phone_keeps_playing(rig: Rig) -> None:
    rig.reader.place("spotify", TRACK)
    rig.run(30)
    rig.soloist.start(rig.clock.now, SIMILAR)
    rig.run(60)
    assert (rig.soloist.status, rig.soloist.uri) == ("playing", SIMILAR)
    rig.remove()
    assert rig.soloist.status == "paused"
    rig.reader.place("spotify", TRACK)
    rig.run()
    assert rig.soloist.uri == TRACK


def test_track_moved_forward_from_the_phone_still_stops(rig: Rig) -> None:
    rig.reader.place("spotify", TRACK)
    rig.run(30)
    rig.soloist.position = 170
    rig.run(20)
    assert rig.soloist.status == "paused"


@pytest.mark.parametrize("previous", ["off", "on"])
def test_single_mode_is_restored(rig: Rig, previous: str) -> None:
    rig.mpd.queue = ["a.mp3", "b.mp3"]
    rig.mpd.single = previous
    rig.reader.place("file", "a.mp3")
    rig.run(5)
    assert rig.mpd.single == "once"
    rig.remove()
    assert rig.mpd.single == previous

    rig.reader.place("file", "a.mp3")
    rig.run(5)
    assert rig.mpd.single == "once"
    rig.mpd.start("b.mp3")
    rig.run(5)
    assert (rig.mpd.single, rig.mpd.state) == (previous, "playing")


def test_single_mode_is_restored_after_the_last_song(rig: Rig) -> None:
    rig.reader.place("file", "a.mp3")
    rig.run(70)
    assert (rig.mpd.state, rig.mpd.single) == ("stopped", "off")


def test_leftover_once_is_not_restored(rig: Rig) -> None:
    rig.mpd.single = "once"
    rig.reader.place("file", "a.mp3")
    rig.run()
    rig.remove()
    assert rig.mpd.single == "off"
