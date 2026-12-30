"""Access to the ACR122U through PC/SC."""

import logging
from dataclasses import dataclass
from typing import Any, Protocol

from .ndef import NdefError, read_text

log = logging.getLogger(__name__)

_GET_UID = [0xFF, 0xCA, 0x00, 0x00, 0x00]


class ReaderUnavailable(Exception):
    """No reader is connected, or the PC/SC service is not reachable."""


class TagReadError(Exception):
    """A tag is present but its memory could not be read."""

    def __init__(self, uid: str, reason: str) -> None:
        super().__init__(reason)
        self.uid = uid


@dataclass(frozen=True)
class Reading:
    uid: str
    text: str | None = None
    error: str | None = None


class TagReader(Protocol):
    def poll(self, known_uid: str | None) -> Reading | None:
        """Return the tag on the reader, None if there is none.

        The memory is not read again for known_uid. Raises ReaderUnavailable or TagReadError.
        """


class PcscReader:
    def __init__(self, name: str) -> None:
        self._name = name
        self._reader: Any = None

    def poll(self, known_uid: str | None) -> Reading | None:
        if self._reader is None:
            self._reader = self._find()
            log.info("Reader: %s", self._reader)
        connection = None
        uid = None
        try:
            connection = self._reader.createConnection()
            connection.connect()
            uid = _transmit(connection, _GET_UID).hex()
            if uid == known_uid:
                return Reading(uid)
            return Reading(uid, text=read_text(lambda page: _read16(connection, page)))
        except NdefError as err:
            return Reading(uid or "", error=str(err))
        except Exception as err:
            # pyscard reports a missing tag, a tag taken away and a missing reader alike
            self._check_still_there()
            if uid is None:
                return None
            raise TagReadError(uid, str(err)) from err
        finally:
            if connection is not None:
                try:
                    connection.disconnect()
                except Exception as err:
                    log.debug("Disconnect: %s", err)

    def _check_still_there(self) -> None:
        name = str(self._reader)
        try:
            present = name in [str(reader) for reader in list_readers()]
        except ReaderUnavailable:
            self._reader = None
            raise
        if not present:
            self._reader = None
            raise ReaderUnavailable(f"{name} was unplugged")

    def _find(self) -> Any:
        found = list_readers()
        for reader in found:
            if self._name.lower() in str(reader).lower():
                return reader
        if found:
            names = ", ".join(str(reader) for reader in found)
            raise ReaderUnavailable(f"no reader named '{self._name}' (found: {names})")
        raise ReaderUnavailable("no NFC reader found")


def list_readers() -> list[Any]:
    try:
        from smartcard.pcsc.PCSCContext import PCSCContext
        from smartcard.System import readers
    except ImportError as err:
        raise ReaderUnavailable(f"pyscard is not usable: {err}") from err
    try:
        return list(readers())
    except Exception as first:
        # pyscard keeps one context, which stays invalid after a restart of pcscd
        try:
            PCSCContext.renewContext()
            return list(readers())
        except Exception:
            raise ReaderUnavailable(f"PC/SC service unavailable: {first}") from first


def _read16(connection: Any, page: int) -> bytes:
    return _transmit(connection, [0xFF, 0xB0, 0x00, page, 0x10])


def _transmit(connection: Any, command: list[int]) -> bytes:
    data, sw1, sw2 = connection.transmit(command)
    if sw1 != 0x90:
        raise OSError(f"the tag refused the command ({sw1:02X} {sw2:02X})")
    return bytes(data)
