"""The main loop: turns tag movements into player calls."""

import logging
from collections.abc import Callable, Mapping
from enum import Enum

from .clock import Clock
from .config import ReaderConfig
from .players import Player, PlayerError
from .reader import ReaderUnavailable, Reading, TagReader, TagReadError
from .tag import Tag, TagError, parse_tag

log = logging.getLogger(__name__)


class State(Enum):
    NO_READER = "no reader"
    NO_TAG = "no tag"
    PLAYING = "playing"
    IGNORED = "ignored"  # a tag is present, but it is unusable or failed to play


class Loop:
    def __init__(
        self,
        reader: TagReader,
        players: Mapping[str, Player],
        clock: Clock,
        config: ReaderConfig,
    ) -> None:
        self._reader = reader
        self._players = players
        self._clock = clock
        self._config = config
        self.state = State.NO_TAG
        self._uid: str | None = None
        self._tag: Tag | None = None  # last tag played successfully
        self._sounding = False  # its sound may go on under an ignored tag
        self._misses = 0
        self._failed_reads = 0
        self._last_problem: str | None = None

    def run(self) -> None:
        while True:
            self._clock.sleep(self.step())

    def step(self) -> float:
        """Run one turn and return the delay before the next one."""
        try:
            reading = self._reader.poll(self._uid)
        except ReaderUnavailable as err:
            self._reader_lost(str(err))
            self._tick()
            return self._config.retry_interval
        except TagReadError as err:
            self._read_failed(err)
            self._tick()
            return self._config.poll_interval
        if self.state is State.NO_READER:
            self.state = State.NO_TAG
            self._last_problem = None
        self._failed_reads = 0
        if reading is None:
            self._missed()
        else:
            self._misses = 0
            if reading.uid != self._uid:
                self._placed(reading)
        self._tick()
        return self._config.poll_interval

    def _placed(self, reading: Reading) -> None:
        self._uid = reading.uid
        self.state = State.IGNORED
        if reading.text is None:
            log.error("Tag %s ignored: %s", reading.uid, reading.error)
            return
        try:
            tag = parse_tag(reading.text)
            player = self._player(tag)
        except TagError as err:
            log.error("Tag %s ignored: %s", reading.uid, err)
            return
        log.info("Tag %s: %s", reading.uid, tag)
        action = player.resume if tag == self._tag else player.play
        if self._attempt(lambda: action(tag.value)):
            self._tag = tag
            self._last_problem = None
            self._sounding = True
            self.state = State.PLAYING

    def _missed(self) -> None:
        self._misses += 1
        if self._uid is not None and self._misses >= self._config.max_misses:
            self._removed()

    def _removed(self) -> None:
        was_playing = self.state is State.PLAYING
        self._uid = None
        self.state = State.NO_TAG
        if was_playing and self._tag:
            self._sounding = False
            log.info("Tag removed: pause")
            self._attempt(self._player(self._tag).pause)

    def _read_failed(self, err: TagReadError) -> None:
        # Often a tag being placed or taken away: only a lasting failure is reported
        self._misses = 0
        self._failed_reads += 1
        if self._failed_reads >= self._config.max_misses:
            self._failed_reads = 0
            self._placed(Reading(err.uid, error=f"unreadable tag: {err}"))

    def _reader_lost(self, reason: str) -> None:
        self._removed()
        self.state = State.NO_READER
        self._misses = self._failed_reads = 0
        self._report(f"{reason}. Trying again every {self._config.retry_interval:g} s")

    def _tick(self) -> None:
        if not self._sounding or self._tag is None:
            return
        try:
            self._player(self._tag).tick()
        except PlayerError as err:
            self._report(str(err))

    def _report(self, problem: str) -> None:
        """Log a problem once, not on every turn."""
        if problem != self._last_problem:
            log.error("%s", problem)
            self._last_problem = problem

    def _player(self, tag: Tag) -> Player:
        try:
            return self._players[tag.kind]
        except KeyError:
            known = ", ".join(self._players)
            raise TagError(f"unknown type '{tag.kind}' (known types: {known})") from None

    @staticmethod
    def _attempt(action: Callable[[], None]) -> bool:
        try:
            action()
            return True
        except PlayerError as err:
            log.error("%s", err)
            return False
