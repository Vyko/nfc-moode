"""Behaviour of the Soloist daemon, shared by the in-memory fake and the fake executable."""

import json
from dataclasses import asdict, dataclass, field
from typing import Any

SIMILAR = "spotify:track:Similar000000000000000"
ALBUM_TRACKS = [f"spotify:track:AlbumTrack00000000000{i}" for i in range(3)]


@dataclass
class SoloistModel:
    running: bool = True
    active: bool = False
    status: str = "idle"
    uri: str | None = None
    duration: float = 180.0
    position: float = 0.0
    updated: float = 0.0
    upcoming: list[str] = field(default_factory=list)
    substitutes: dict[str, str] = field(default_factory=dict)
    remote_plays: list[str] = field(default_factory=list)

    @classmethod
    def from_json(cls, text: str) -> "SoloistModel":
        return cls(**json.loads(text))

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    def ctl(self, now: float, *args: str) -> tuple[int, str, str]:
        if not self.running:
            return 2, "", "connection refused"
        self.advance(now)
        match args:
            case ("now", "--json"):
                return 0, json.dumps(self._snapshot()), ""
            case ("activate",):
                self.active = True
            case ("deactivate",):
                self.active, self.status = False, "paused"
            case ("pause",):
                self.status = "paused"
            case ("play",) if self.uri:
                self.status = "playing"
            case ("play", uri) if not self.active:
                self.remote_plays.append(uri)
            case ("play", uri):
                self.start(now, uri)
            case _:
                return 1, "", "bad arguments"
        return 0, "", ""

    def start(self, now: float, uri: str) -> None:
        tracks = list(ALBUM_TRACKS) if ":album:" in uri else [self.substitutes.get(uri, uri)]
        self.uri, self.upcoming = tracks[0], tracks[1:]
        self.status, self.position, self.updated = "playing", 0.0, now

    def advance(self, now: float) -> None:
        if self.status == "playing":
            self.position += now - self.updated
            while self.position >= self.duration:
                self.position -= self.duration
                self.uri = self.upcoming.pop(0) if self.upcoming else SIMILAR
        self.updated = now

    def _snapshot(self) -> dict[str, Any]:
        item = {"uri": self.uri, "decorations": {"playback": {"duration_ms": self.duration * 1000}}}
        return {
            "type": "playback_state",
            "status": self.status,
            "item": item if self.uri else None,
            "position": {
                "position_ms": int(self.position * 1000),
                "timestamp_ms": int(self.updated * 1000),
            },
            "is_active": self.active,
        }
