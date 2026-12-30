"""Time source, replaceable in tests."""

import time
from collections.abc import Callable
from typing import Protocol


class Clock(Protocol):
    def monotonic(self) -> float: ...

    def time(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class SystemClock:
    def monotonic(self) -> float:
        return time.monotonic()

    def time(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def wait_for(clock: Clock, test: Callable[[], bool], timeout: float) -> bool:
    end = clock.monotonic() + timeout
    while not test():
        if clock.monotonic() >= end:
            return False
        clock.sleep(0.2)
    return True
