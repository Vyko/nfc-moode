"""Files and radio stations, played by MPD through the moOde API."""

import logging
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests

from ..clock import Clock, wait_for
from ..config import MoodeConfig
from .base import Player, PlayerError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class MpdStatus:
    state: str
    file: str
    single: str


class Mpd:
    """MPD access through mpc, shared by the file and radio players."""

    def __init__(self, config: MoodeConfig) -> None:
        self._command = ["mpc", "-h", config.mpd_host, "-p", str(config.mpd_port)]
        self._timeout = config.timeout
        self._previous_single: str | None = None

    def run(self, *args: str) -> str:
        try:
            result = subprocess.run(
                [*self._command, *args], capture_output=True, text=True, timeout=self._timeout
            )
        except OSError as err:
            raise PlayerError(f"cannot run mpc: {err}") from err
        except subprocess.TimeoutExpired as err:
            raise PlayerError("MPD does not answer") from err
        if result.returncode:
            raise PlayerError(f"mpc {' '.join(args)} failed: {result.stderr.strip()}")
        return result.stdout.strip()

    def status(self) -> MpdStatus:
        state, _, single = self.run("status", "%state% %single%").partition(" ")
        return MpdStatus(state, self.run("current", "-f", "%file%"), single)

    def stop(self) -> None:
        self.run("stop")
        self.restore_single()

    def stop_after_current(self) -> None:
        if self._previous_single is None:
            single = self.status().single
            # "once" can only be a leftover: MPD clears it at the end of the song
            self._previous_single = "off" if single == "once" else single
        self.run("single", "once")

    def restore_single(self) -> None:
        if self._previous_single is not None:
            self.run("single", self._previous_single)
            self._previous_single = None


class MoodePlayer(Player):
    def __init__(
        self,
        config: MoodeConfig,
        clock: Clock,
        mpd: Mpd,
        free_output: Callable[[], None],
        *,
        radio: bool = False,
    ) -> None:
        self._config = config
        self._clock = clock
        self._mpd = mpd
        self._free_output = free_output
        self._radio = radio
        self._file: str | None = None  # what MPD reports for the value being played
        self._next_check = 0.0

    def play(self, value: str) -> None:
        item = self._item(value)
        if "://" not in item and not (Path(self._config.music_root) / item).exists():
            raise PlayerError(f"not found in the moOde library: {item}")
        self._file = None
        self._free_output()
        self._mpd.restore_single()
        self._play_item(item)
        if not wait_for(self._clock, lambda: self._is_playing(item), self._config.timeout):
            raise PlayerError(f"MPD did not start {item}. Is the moOde library up to date?")
        self._started()
        log.info("moOde plays %s", item)

    def pause(self) -> None:
        self._mpd.run("pause")
        self._mpd.restore_single()

    def resume(self, value: str) -> None:
        status = self._mpd.status()
        if self._file and status.file == self._file and status.state in ("playing", "paused"):
            self._free_output()
            self._mpd.run("play")
            self._started()
            log.info("moOde resumes %s", self._file)
        else:
            self.play(value)

    def release(self) -> None:
        self._file = None
        try:
            self._mpd.stop()
        except PlayerError as err:
            log.warning("Could not stop MPD: %s", err)

    def tick(self) -> None:
        """Give the single mode back once the file has ended or was replaced."""
        if self._radio or not self._file or self._clock.monotonic() < self._next_check:
            return
        self._next_check = self._clock.monotonic() + self._config.poll_interval
        status = self._mpd.status()
        if status.file != self._file or status.state == "stopped":
            self._mpd.restore_single()
            self._file = None
            log.info("End of file, or replaced from moOde")

    def _started(self) -> None:
        if not self._radio:
            self._mpd.stop_after_current()
        self._file = self._mpd.status().file
        self._next_check = 0.0

    def _is_playing(self, item: str) -> bool:
        status = self._mpd.status()
        if status.state != "playing":
            return False
        # MPD reports another name for stations, cue sheets and folders
        if self._radio or item.endswith(".cue"):
            return True
        return status.file == item or status.file.startswith(f"{item}/")

    def _item(self, value: str) -> str:
        if not self._radio or value.startswith(("http://", "https://")):
            return value
        return f"RADIO/{value.removeprefix('RADIO/').removesuffix('.pls')}.pls"

    def _play_item(self, item: str) -> None:
        try:
            response = requests.get(
                self._config.url,
                params={"cmd": f"play_item {item}"},
                timeout=self._config.timeout,
            )
            response.raise_for_status()
        except requests.RequestException as err:
            raise PlayerError(f"moOde does not answer: {err}") from err
