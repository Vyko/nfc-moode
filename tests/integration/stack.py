"""A real MPD with a null output, a minimal moOde API and a fake soloist executable."""

import shutil
import socket
import subprocess
import threading
import time
import wave
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from soloist_model import SoloistModel

from nfc_moode.clock import SystemClock
from nfc_moode.config import Config, MoodeConfig, SoloistConfig
from nfc_moode.players import Player, build_players

FAKE_SOLOIST = Path(__file__).with_name("fake_soloist.py")


def wait_until(test: Callable[[], bool], timeout: float = 8.0) -> None:
    end = time.monotonic() + timeout
    while not test():
        assert time.monotonic() < end, "condition not reached in time"
        time.sleep(0.05)


def write_song(path: Path, seconds: float) -> None:
    with wave.open(str(path), "wb") as song:
        song.setnchannels(1)
        song.setsampwidth(2)
        song.setframerate(44100)
        song.writeframes(b"\0\0" * int(44100 * seconds))


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@dataclass
class Stack:
    config: Config
    players: dict[str, Player]
    model_file: Path

    def mpc(self, *args: str) -> str:
        port = str(self.config.moode.mpd_port)
        command = ["mpc", "-h", "127.0.0.1", "-p", port, *args]
        return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()

    @property
    def state(self) -> str:
        return self.mpc("status", "%state%")

    @property
    def single(self) -> str:
        return self.mpc("status", "%single%")

    @property
    def file(self) -> str:
        return self.mpc("current", "-f", "%file%")

    def play_item(self, item: str) -> None:
        """What moOde does: play a queued item, or add it at the end of the queue."""
        if item.startswith("RADIO/"):
            text = (Path(self.config.moode.music_root) / item).read_text()
            item = text.split("File1=")[1].splitlines()[0]
        queue = self.mpc("playlist", "-f", "%file%").splitlines()
        if item not in queue:
            if subprocess.run(
                ["mpc", "-h", "127.0.0.1", "-p", str(self.config.moode.mpd_port), "add", item],
                capture_output=True,
            ).returncode:
                return
            queue.append(item)
        self.mpc("play", str(queue.index(item) + 1))

    def start_soloist(self, duration: float = 3.0) -> None:
        self.model_file.parent.mkdir(exist_ok=True)
        self.model_file.write_text(SoloistModel(duration=duration, updated=time.time()).to_json())

    @property
    def soloist(self) -> SoloistModel:
        model = SoloistModel.from_json(self.model_file.read_text())
        model.advance(time.time())
        return model

    def remote_start(self, uri: str) -> None:
        model = self.soloist
        model.start(time.time(), uri)
        self.model_file.write_text(model.to_json())


@pytest.fixture
def stack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Stack]:
    if not shutil.which("mpd") or not shutil.which("mpc"):
        pytest.skip("mpd and mpc are needed")
    music = tmp_path / "music"
    (music / "RADIO").mkdir(parents=True)
    write_song(music / "short.wav", 1.5)
    write_song(music / "long.wav", 60)
    write_song(music / "other.wav", 60)
    port, web_port = free_port(), free_port()
    (music / "RADIO" / "Fluid.pls").write_text(
        f"[playlist]\nFile1=http://127.0.0.1:{web_port}/stream.wav\n"
    )
    conf = tmp_path / "mpd.conf"
    conf.write_text(
        f'music_directory "{music}"\n'
        f'db_file "{tmp_path}/db"\n'
        f'state_file "{tmp_path}/state"\n'
        f'bind_to_address "127.0.0.1"\nport "{port}"\n'
        'audio_output {\n type "null"\n name "null"\n}\n'
    )
    config = Config(
        moode=MoodeConfig(
            url=f"http://127.0.0.1:{web_port}/command/",
            music_root=str(music),
            mpd_host="127.0.0.1",
            mpd_port=port,
            timeout=3.0,
            poll_interval=0.1,
        ),
        soloist=SoloistConfig(
            binary=str(FAKE_SOLOIST),
            data_dir=str(tmp_path / "soloist"),
            start_timeout=2.0,
            release_timeout=1.0,
            poll_interval=0.3,
            end_margin=1.0,
        ),
    )
    monkeypatch.setattr("nfc_moode.players.soloist.audio_output_closed", lambda: True)
    stack = Stack(config, build_players(config, SystemClock()), tmp_path / "soloist" / "model.json")
    song = (music / "long.wav").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            url = urlparse(self.path)
            body, content_type = song, "audio/x-wav"
            if url.path == "/command/":
                name, _, item = parse_qs(url.query)["cmd"][0].partition(" ")
                assert name == "play_item"
                stack.play_item(item)
                body, content_type = b'{"info":"OK"}', "application/json"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            with suppress(OSError):  # MPD may close the stream
                self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", web_port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log_file = (tmp_path / "mpd.log").open("w")
    mpd = subprocess.Popen(["mpd", "--no-daemon", "--stderr", str(conf)], stderr=log_file)
    try:

        def answers() -> bool:
            command = ["mpc", "-h", "127.0.0.1", "-p", str(port), "update", "--wait"]
            return subprocess.run(command, capture_output=True).returncode == 0

        wait_until(answers)
        yield stack
    finally:
        mpd.terminate()
        mpd.wait(5)
        server.shutdown()
        server.server_close()
        log_file.close()
