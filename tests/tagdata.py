"""Builders for the raw contents of NTAG215 tags."""

USER_MEMORY = 504


def record(rtype: bytes, payload: bytes, *, tnf: int = 1) -> bytes:
    if len(payload) < 256:
        return bytes([0xD0 | tnf, len(rtype), len(payload)]) + rtype + payload
    return bytes([0xC0 | tnf, len(rtype)]) + len(payload).to_bytes(4, "big") + rtype + payload


def text_record(text: str, encoding: str = "utf-8") -> bytes:
    status = 2 | (0x80 if encoding.startswith("utf-16") else 0)
    return record(b"T", bytes([status]) + b"en" + text.encode(encoding))


def tlv(message: bytes) -> bytes:
    if len(message) < 0xFF:
        return bytes([0x03, len(message)]) + message + b"\xfe"
    return b"\x03\xff" + len(message).to_bytes(2, "big") + message + b"\xfe"


class Memory:
    """Serves 16-byte reads like the ACR122U does."""

    def __init__(self, content: bytes) -> None:
        self.content = content.ljust(USER_MEMORY + 16, b"\0")
        self.pages: list[int] = []

    def __call__(self, page: int) -> bytes:
        self.pages.append(page)
        start = (page - 4) * 4
        return self.content[start : start + 16]
