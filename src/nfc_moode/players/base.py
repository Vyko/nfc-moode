"""Common interface of the audio players."""

from abc import ABC, abstractmethod


class PlayerError(Exception):
    """A playback problem, with a message meant for the log."""


class Player(ABC):
    @abstractmethod
    def play(self, value: str) -> None:
        """Start a value from the beginning."""

    @abstractmethod
    def pause(self) -> None:
        """Pause the sound."""

    @abstractmethod
    def resume(self, value: str) -> None:
        """Continue the last value, or restart it if it had ended."""

    @abstractmethod
    def release(self) -> None:
        """Free the audio output for another player. Must not raise PlayerError."""

    @abstractmethod
    def tick(self) -> None:
        """Called on every loop turn while the tag stays on the reader."""
