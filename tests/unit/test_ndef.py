import pytest
from tagdata import Memory, record, text_record, tlv

from nfc_moode.ndef import NdefError, decode_message, read_text


@pytest.mark.parametrize("text", ["a", "Les Trois Petits Cochons à l'école", "é" * 200])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16", "utf-16-be"])
def test_text_encodings(text: str, encoding: str) -> None:
    assert read_text(Memory(tlv(text_record(text, encoding)))) == text


def test_reads_only_the_needed_pages() -> None:
    memory = Memory(tlv(text_record("short")))
    read_text(memory)
    assert memory.pages == [4]


def test_text_filling_the_tag() -> None:
    text = "x" * 485
    assert read_text(Memory(tlv(text_record(text)))) == text


def test_skips_other_tlvs_and_padding() -> None:
    lock_control = b"\x01\x03\xa0\x0c\x34"
    assert read_text(Memory(b"\0\0" + lock_control + tlv(text_record("ok")))) == "ok"


def test_skips_records_of_other_types() -> None:
    other = bytearray(record(b"image/png", b"data", tnf=2))
    other[0] &= ~0x40
    assert decode_message(bytes(other) + text_record("ok")) == "ok"


def test_record_with_id() -> None:
    assert decode_message(b"\xd9\x01\x03\x02Tid\x00ok") == "ok"


def test_uri_record() -> None:
    assert decode_message(record(b"U", b"\x04example.com")) == "https://example.com"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"", "empty"),
        (b"\xfe", "empty"),
        (b"\x03\x00\xfe", "no text record"),
        (b"\x03\xff\x02\x00", "larger than"),
        (b"\x03\x04\xd1\x01\x50T\xfe", "truncated"),
        (b"\x03\x01\xd1\xfe", "truncated"),
        (tlv(record(b"T", b"\x02en\xff\xfe\xff")), "invalid utf-8"),
        (tlv(record(b"T", b"\x82en\x00")), "invalid utf-16"),
        (tlv(record(b"image/png", b"data", tnf=2)), "no text record"),
        (b"\xff" * 520, "empty"),
    ],
)
def test_unusable_tags(content: bytes, message: str) -> None:
    with pytest.raises(NdefError, match=message):
        read_text(Memory(content))
