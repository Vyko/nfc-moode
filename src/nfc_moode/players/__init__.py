"""Audio players, by tag type."""

from ..clock import Clock
from ..config import Config
from .base import Player, PlayerError
from .moode import MoodePlayer, Mpd
from .soloist import SoloistPlayer

__all__ = ["Player", "PlayerError", "build_players"]


def build_players(config: Config, clock: Clock) -> dict[str, Player]:
    mpd = Mpd(config.moode)
    spotify = SoloistPlayer(config.soloist, clock, free_output=lambda: file.release())
    file = MoodePlayer(config.moode, clock, mpd, free_output=spotify.release)
    radio = MoodePlayer(config.moode, clock, mpd, free_output=spotify.release, radio=True)
    return {"file": file, "radio": radio, "spotify": spotify}
