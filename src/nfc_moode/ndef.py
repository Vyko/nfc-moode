"""Decode the NDEF text stored on NTAG21x tags."""

from collections.abc import Callable

USER_MEMORY = 504
FIRST_USER_PAGE = 4
PAGE_SIZE = 4

_URI_PREFIXES = {0: "", 1: "http://www.", 2: "https://www.", 3: "http://", 4: "https://"}


class NdefError(Exception):
    """The tag holds no usable NDEF text."""


def read_text(read16: Callable[[int], bytes]) -> str:
    """Return the tag text; read16(page) returns the 16 bytes starting at that page."""
    buf = bytearray()

    def need(size: int) -> None:
        while len(buf) < size:
            buf.extend(read16(FIRST_USER_PAGE + len(buf) // PAGE_SIZE))

    i = 0
    while i < USER_MEMORY:
        need(i + 4)
        tag = buf[i]
        if tag == 0x00:
            i += 1
            continue
        if tag == 0xFE:
            break
        size, start = buf[i + 1], i + 2
        if size == 0xFF:
            size, start = int.from_bytes(buf[i + 2 : i + 4], "big"), i + 4
        if tag == 0x03:
            if start + size > USER_MEMORY:
                raise NdefError("corrupted tag: NDEF message larger than the tag memory")
            need(start + size)
            return decode_message(bytes(buf[start : start + size]))
        i = start + size
    raise NdefError("empty tag: no NDEF message")


def decode_message(message: bytes) -> str:
    """Return the first Text or URI record of an NDEF message."""
    pos = 0

    def take(size: int) -> bytes:
        nonlocal pos
        chunk = message[pos : pos + size]
        if len(chunk) != size:
            raise NdefError("corrupted tag: truncated NDEF record")
        pos += size
        return chunk

    while pos < len(message):
        header = take(1)[0]
        type_length = take(1)[0]
        payload_length = int.from_bytes(take(1 if header & 0x10 else 4), "big")
        id_length = take(1)[0] if header & 0x08 else 0
        record_type = take(type_length)
        take(id_length)
        payload = take(payload_length)
        if header & 0x07 == 1 and payload:
            if record_type == b"T":
                return _decode_text(payload)
            if record_type == b"U":
                return _URI_PREFIXES.get(payload[0], "") + _decode(payload[1:], "utf-8")
        if header & 0x40:
            break
    raise NdefError("no text record on the tag")


def _decode_text(payload: bytes) -> str:
    status = payload[0]
    data = payload[1 + (status & 0x3F) :]
    encoding = "utf-8"
    if status & 0x80:
        # Without a byte order mark, the NFC Forum text record is big-endian
        has_bom = data[:2] in (b"\xff\xfe", b"\xfe\xff")
        encoding = "utf-16" if has_bom else "utf-16-be"
    return _decode(data, encoding).strip()


def _decode(data: bytes, encoding: str) -> str:
    try:
        return data.decode(encoding)
    except UnicodeDecodeError as err:
        raise NdefError(f"corrupted tag: invalid {encoding} text") from err
