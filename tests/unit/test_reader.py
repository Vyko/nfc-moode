"""PcscReader against a fake pyscard."""

import sys
from types import ModuleType

import pytest
from tagdata import Memory, text_record, tlv

from nfc_moode.reader import PcscReader, ReaderUnavailable, Reading, TagReadError

NAME = "ACS ACR122U PICC Interface 00 00"


class FakePcsc:
    def __init__(self) -> None:
        self.names = [NAME]
        self.memory: Memory | None = None
        self.refuse_memory = False
        self.stale_context = False
        self.service_running = True

    def readers(self) -> list["FakePcscReader"]:
        if self.stale_context or not self.service_running:
            raise RuntimeError("service not available")
        return [FakePcscReader(self, name) for name in self.names]

    def renew(self) -> None:
        self.stale_context = False


class FakePcscReader:
    def __init__(self, pcsc: FakePcsc, name: str) -> None:
        self.pcsc = pcsc
        self.name = name

    def __str__(self) -> str:
        return self.name

    def createConnection(self) -> "FakePcscReader":
        return self

    def connect(self) -> None:
        if self.pcsc.stale_context or self.name not in self.pcsc.names or not self.pcsc.memory:
            raise RuntimeError("no card")

    def disconnect(self) -> None:
        raise RuntimeError("not connected")

    def transmit(self, command: list[int]) -> tuple[list[int], int, int]:
        assert self.pcsc.memory
        if command == [0xFF, 0xCA, 0, 0, 0]:
            return [0x04, 0xAB], 0x90, 0x00
        assert (command[:3], command[4]) == ([0xFF, 0xB0, 0], 16)
        if self.pcsc.refuse_memory:
            return [], 0x63, 0x00
        return list(self.pcsc.memory(command[3])), 0x90, 0x00


@pytest.fixture
def pcsc(monkeypatch: pytest.MonkeyPatch) -> FakePcsc:
    fake = FakePcsc()
    context = type("PCSCContext", (), {"renewContext": staticmethod(fake.renew)})
    contents: dict[str, dict[str, object]] = {
        "smartcard": {},
        "smartcard.System": {"readers": fake.readers},
        "smartcard.pcsc": {},
        "smartcard.pcsc.PCSCContext": {"PCSCContext": context},
    }
    for name, attributes in contents.items():
        module = ModuleType(name)
        for key, value in attributes.items():
            setattr(module, key, value)
        monkeypatch.setitem(sys.modules, name, module)
    return fake


def test_reads_a_tag_once(pcsc: FakePcsc) -> None:
    reader = PcscReader("acr122")
    assert reader.poll(None) is None
    pcsc.memory = Memory(tlv(text_record("hello")))
    assert reader.poll(None) == Reading("04ab", text="hello")
    pcsc.memory.pages.clear()
    assert reader.poll("04ab") == Reading("04ab")
    assert pcsc.memory.pages == []


def test_blank_tag(pcsc: FakePcsc) -> None:
    pcsc.memory = Memory(b"")
    reading = PcscReader("ACR122").poll(None)
    assert reading and reading.text is None and "empty" in (reading.error or "")


def test_refused_memory(pcsc: FakePcsc) -> None:
    pcsc.memory, pcsc.refuse_memory = Memory(b""), True
    with pytest.raises(TagReadError) as err:
        PcscReader("ACR122").poll(None)
    assert err.value.uid == "04ab"


def test_unplugged_then_plugged_again_under_another_name(pcsc: FakePcsc) -> None:
    reader = PcscReader("ACR122")
    reader.poll(None)
    pcsc.names = []
    with pytest.raises(ReaderUnavailable, match="unplugged"):
        reader.poll(None)
    with pytest.raises(ReaderUnavailable, match="no NFC reader"):
        reader.poll(None)
    pcsc.names = [NAME.replace("00 00", "01 00")]
    pcsc.memory = Memory(tlv(text_record("back")))
    assert reader.poll(None) == Reading("04ab", text="back")


def test_restart_of_pcscd(pcsc: FakePcsc) -> None:
    pcsc.memory = Memory(tlv(text_record("hello")))
    reader = PcscReader("ACR122")
    assert reader.poll(None)
    pcsc.stale_context = True
    assert reader.poll(None) is None
    assert reader.poll(None) == Reading("04ab", text="hello")


def test_pcscd_stopped(pcsc: FakePcsc) -> None:
    pcsc.service_running = False
    with pytest.raises(ReaderUnavailable, match="service unavailable"):
        PcscReader("ACR122").poll(None)


def test_other_reader(pcsc: FakePcsc) -> None:
    pcsc.names = ["Some other reader"]
    with pytest.raises(ReaderUnavailable, match="Some other reader"):
        PcscReader("ACR122").poll(None)
