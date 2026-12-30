"""Spotify, played by the Soloist renderer of moOde."""

import json
import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from glob import glob
from pathlib import Path

from ..clock import Clock, wait_for
from ..config import SoloistConfig
from ..tag import TagError, spotify_uri
from .base import Player, PlayerError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SoloistState:
    active: bool
    status: str
    uri: str | None
    left: float | None  # seconds before the end of the track

    @property
    def playing(self) -> bool:
        return self.status in ("playing", "buffering")


def audio_output_closed() -> bool:
    for path in glob("/proc/asound/card*/pcm*p/sub*/hw_params"):
        try:
            if Path(path).read_text().strip() != "closed":
                return False
        except OSError:
            continue
    return True


class SoloistPlayer(Player):
    def __init__(
        self,
        config: SoloistConfig,
        clock: Clock,
        free_output: Callable[[], None],
        output_closed: Callable[[], bool] = audio_output_closed,
    ) -> None:
        self._config = config
        self._clock = clock
        self._free_output = free_output
        self._output_closed = output_closed
        self._reset()

    def _reset(self) -> None:
        self._track: str | None = None  # single track to stop at its end
        self._ends_at: float | None = None
        self._next_check = 0.0
        self._paused_uri: str | None = None

    def state(self) -> SoloistState:
        try:
            data = json.loads(self._ctl("now", "--json"))
            item = data.get("item") or {}
            playback = (item.get("decorations") or {}).get("playback") or {}
            position = data.get("position") or {}
            status = data.get("status") or "idle"
            left = None
            if playback.get("duration_ms") and position.get("position_ms") is not None:
                left = (playback["duration_ms"] - position["position_ms"]) / 1000
                if status == "playing" and position.get("timestamp_ms"):
                    left -= max(0.0, self._clock.time() - position["timestamp_ms"] / 1000)
            return SoloistState(bool(data.get("is_active")), status, item.get("uri"), left)
        except (ValueError, TypeError, AttributeError) as err:
            raise PlayerError(f"unexpected answer from Soloist: {err}") from err

    def play(self, value: str) -> None:
        try:
            uri = spotify_uri(value)
        except TagError as err:
            raise PlayerError(str(err)) from err
        # Fails here, before the current sound is stopped, if Soloist is not running
        before = self.state()
        self._reset()
        self._free_output()
        if not before.active:
            # Otherwise Spotify would play on its current device, such as a phone
            self._ctl("activate")
            if not wait_for(self._clock, lambda: self.state().active, self._config.start_timeout):
                raise PlayerError("Soloist could not become the active Spotify device")
            before = self.state()
        self._ctl("play", uri)

        def started() -> bool:
            now = self.state()
            return now.playing and now.uri is not None and (now.uri == uri or now.uri != before.uri)

        wait_for(self._clock, started, self._config.start_timeout)
        now = self.state()
        if not now.playing:
            raise PlayerError(f"Soloist did not start {uri}")
        if uri.split(":")[1] in ("track", "episode"):
            # Spotify may play another release of the requested track
            self._follow(now)
        log.info("Spotify plays %s", uri)

    def pause(self) -> None:
        self.tick()
        now = self.state()
        if not now.active:
            return
        if now.playing:
            self._ctl("pause")
        elif now.status != "paused":
            return
        self._paused_uri = now.uri

    def resume(self, value: str) -> None:
        paused_uri, now = self._paused_uri, self.state()
        ended = self._is_single(value) and (self._track is None or now.uri != self._track)
        if paused_uri is None or not now.active or ended:
            self.play(value)
            return
        self._free_output()
        self._ctl("play")
        self._paused_uri = None
        self._next_check = 0.0
        log.info("Spotify resumes %s", now.uri)

    def release(self) -> None:
        self._reset()
        try:
            if not self.state().active:
                return
            self._ctl("deactivate")
            timeout = self._config.release_timeout
            wait_for(self._clock, lambda: not self.state().active, timeout)
            if not wait_for(self._clock, self._output_closed, timeout):
                log.warning("The audio output is still in use after leaving Spotify")
        except PlayerError as err:
            log.debug("Nothing to release: %s", err)

    def tick(self) -> None:
        """Stop a single track at its end, where Spotify would go on with similar ones."""
        clock = self._clock.monotonic()
        if self._track is None or clock < self._next_check:
            return
        self._next_check = clock + self._config.poll_interval
        now = self.state()
        if now.uri is None or now.uri == self._track:
            self._follow(now)
            return
        remaining = 0.0 if self._ends_at is None else self._ends_at - clock
        self._track = None
        if remaining > self._config.end_margin:
            log.info("Track changed from the Spotify app: leaving it playing")
        elif now.active and now.playing:
            self._ctl("pause")
            log.info("End of the Spotify track")

    def _follow(self, now: SoloistState) -> None:
        clock = self._clock.monotonic()
        self._track = now.uri or self._track
        self._ends_at = None if now.left is None else clock + now.left
        delay = self._config.poll_interval
        if now.left is not None and now.playing:
            delay = min(delay, max(now.left, 0.2))
        self._next_check = clock + delay

    @staticmethod
    def _is_single(value: str) -> bool:
        return spotify_uri(value).split(":")[1] in ("track", "episode")

    def _ctl(self, *args: str) -> str:
        command = [self._config.binary, "ctl", "-D", self._config.data_dir, *args]
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, timeout=self._config.command_timeout
            )
        except FileNotFoundError as err:
            raise PlayerError(
                "Soloist is not installed: install it from Renderer Config in moOde"
            ) from err
        except OSError as err:
            raise PlayerError(f"cannot run Soloist: {err}") from err
        except subprocess.TimeoutExpired as err:
            raise PlayerError("Soloist does not answer") from err
        if result.returncode == 2:
            raise PlayerError(
                "Soloist is not running: turn it on in Renderer Config in moOde, "
                "and reinstall it there if it has expired"
            )
        if result.returncode:
            detail = (result.stderr or result.stdout).strip()
            raise PlayerError(
                f"Soloist refused '{args[0]}': {detail}. If it is not connected, "
                "select it once in the Spotify app"
            )
        return result.stdout
