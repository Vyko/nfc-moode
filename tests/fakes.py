"""In-memory stand-ins for the reader, the clock, MPD and Soloist."""

import json
from collections.abc import Callable

from soloist_model import SoloistModel

from nfc_moode.config import Config, MoodeConfig, SoloistConfig
from nfc_moode.players import Player, PlayerError
from nfc_moode.players.moode import MoodePlayer, Mpd
from nfc_moode.players.soloist import SoloistPlayer
from nfc_moode.reader import ReaderUnavailable, Reading, TagReadError


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeReader:
    """What is on the reader: nothing, a tag, an unreadable tag, or no reader at all."""

    def __init__(self) -> None:
        self.reading: Reading | None = None
        self.plugged = True
        self.memory_readable = True

    def place(self, kind: str, value: str, uid: str = "") -> None:
        self.place_text(json.dumps({"type": kind, "value": value}), uid)

    def place_text(self, text: str, uid: str = "") -> None:
        self.reading = Reading(uid or f"uid-{text}", text=text)

    def place_unreadable(self, error: str) -> None:
        self.reading = Reading("uid-unreadable", error=error)

    def remove(self) -> None:
        self.reading = None

    def poll(self, known_uid: str | None) -> Reading | None:
        if not self.plugged:
            raise ReaderUnavailable("no NFC reader found")
        if self.reading and self.reading.uid != known_uid and not self.memory_readable:
            raise TagReadError(self.reading.uid, "refused")
        return self.reading


class FakeMpd(Mpd):
    """Replaces the mpc command, with songs of a fixed length."""

    LENGTH = 60.0

    def __init__(self, config: MoodeConfig, clock: FakeClock) -> None:
        super().__init__(config)
        self.clock = clock
        self.queue: list[str] = []
        self.index = 0
        self.state = "stopped"
        self.single = "off"
        self.elapsed = 0.0
        self.updated = clock.now

    @property
    def file(self) -> str:
        return self.queue[self.index] if self.state != "stopped" else ""

    def start(self, file: str) -> None:
        self.advance()
        if file not in self.queue:
            self.queue.append(file)
        self.index, self.state, self.elapsed = self.queue.index(file), "playing", 0.0

    def advance(self) -> None:
        elapsed = self.clock.now - self.updated
        self.updated = self.clock.now
        if self.state != "playing" or self.file.startswith("http"):
            return
        self.elapsed += elapsed
        if self.elapsed >= self.LENGTH:
            self.elapsed = 0.0
            if self.index + 1 == len(self.queue):
                self.state = "stopped"
                return
            self.index += 1
            if self.single == "once":
                self.state, self.single = "paused", "off"

    def run(self, *args: str) -> str:
        self.advance()
        match args:
            case ("status", _):
                return f"{self.state} {self.single}"
            case ("current", *_):
                return self.file
            case ("single", mode):
                self.single = mode
            case ("stop",):
                self.state = "stopped"
            case ("pause",) if self.state == "playing":
                self.state = "paused"
            case ("play",) if self.queue:
                self.state = "playing"
        return ""


class FakeMoodePlayer(MoodePlayer):
    """Replaces the HTTP call to moOde."""

    def _play_item(self, item: str) -> None:
        assert isinstance(self._mpd, FakeMpd)
        self._mpd.start(f"http://stream/{item}" if item.startswith("RADIO/") else item)


class FakeSoloistPlayer(SoloistPlayer):
    """Replaces the soloist command."""

    def __init__(
        self,
        config: SoloistConfig,
        clock: FakeClock,
        free_output: Callable[[], None],
        model: SoloistModel,
    ) -> None:
        super().__init__(config, clock, free_output, output_closed=lambda: True)
        self.clock = clock
        self.model = model

    def _ctl(self, *args: str) -> str:
        code, out, err = self.model.ctl(self.clock.now, *args)
        if code:
            raise PlayerError(f"Soloist error {code}: {err}")
        return out


def fake_players(
    config: Config, clock: FakeClock, mpd: FakeMpd, model: SoloistModel
) -> dict[str, Player]:
    spotify = FakeSoloistPlayer(config.soloist, clock, lambda: file.release(), model)
    file = FakeMoodePlayer(config.moode, clock, mpd, spotify.release)
    radio = FakeMoodePlayer(config.moode, clock, mpd, spotify.release, radio=True)
    return {"file": file, "radio": radio, "spotify": spotify}
