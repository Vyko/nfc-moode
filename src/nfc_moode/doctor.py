"""Check the installation and tell how to fix each problem."""

import re
import shutil
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path

import requests

from .config import Config, SoloistConfig
from .reader import ReaderUnavailable, list_readers

KERNEL_MODULES = ("pn533_usb", "pn533")
MODPROBE_DIRS = (Path("/etc/modprobe.d"), Path("/usr/lib/modprobe.d"))
PROC_MODULES = Path("/proc/modules")
SOLOIST_LIFETIME = timedelta(days=90)  # same limit as in moOde


class Level(Enum):
    OK = "OK"
    WARNING = "WARN"
    ERROR = "FAIL"


@dataclass(frozen=True)
class Result:
    level: Level
    name: str
    detail: str
    fix: str = ""


def run_checks(config: Config) -> Iterator[Result]:
    checks: tuple[Callable[[], Result], ...] = (
        check_pcscd,
        check_modules,
        lambda: check_reader(config.reader.name),
        lambda: check_moode(config.moode.url),
        lambda: check_music_root(config.moode.music_root),
        lambda: check_mpc(config.moode.mpd_host, config.moode.mpd_port),
        lambda: check_soloist(config.soloist),
        check_service,
    )
    for check in checks:
        yield check()


def report(results: Iterator[Result]) -> int:
    """Print the results and return the exit code."""
    failed = False
    for result in results:
        print(f"[{result.level.value:^4}] {result.name}: {result.detail}")
        if result.fix:
            print(f"       -> {result.fix}")
        failed = failed or result.level is Level.ERROR
    return int(failed)


def _run(*command: str) -> tuple[int, str]:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as err:
        return 127, str(err)
    return done.returncode, (done.stdout or done.stderr).strip()


def check_pcscd() -> Result:
    code, state = _run("systemctl", "is-active", "pcscd.socket")
    if code == 0:
        return Result(Level.OK, "pcscd", "socket active")
    fix = "sudo apt install pcscd && sudo systemctl enable --now pcscd.socket"
    return Result(Level.ERROR, "pcscd", state or "inactive", fix)


def check_modules() -> Result:
    name = "kernel modules"
    loaded = {line.split()[0] for line in _read(PROC_MODULES).splitlines() if line.strip()}
    active = [module for module in KERNEL_MODULES if module in loaded]
    if active:
        return Result(
            Level.ERROR,
            name,
            f"{', '.join(active)} loaded: the kernel holds the reader",
            "sudo modprobe -r pn533_usb pn533, then plug the reader again",
        )
    rules = "\n".join(
        _read(path) for folder in MODPROBE_DIRS if folder.is_dir() for path in folder.glob("*.conf")
    )
    missing = [m for m in KERNEL_MODULES if not re.search(rf"^\s*blacklist\s+{m}\s*$", rules, re.M)]
    if missing:
        fix = "run install.sh again: it writes /etc/modprobe.d/nfc-moode.conf"
        return Result(Level.ERROR, name, f"{', '.join(missing)} not blocked", fix)
    return Result(Level.OK, name, "blocked")


def check_reader(wanted: str) -> Result:
    try:
        names = [str(reader) for reader in list_readers()]
    except ReaderUnavailable as err:
        return Result(Level.ERROR, "reader", str(err), "sudo systemctl restart pcscd.socket")
    for name in names:
        if wanted.lower() in name.lower():
            return Result(Level.OK, "reader", name)
    if names:
        fix = "set reader.name in /etc/nfc-moode/config.toml"
        return Result(Level.ERROR, "reader", f"no '{wanted}' among: {', '.join(names)}", fix)
    return Result(Level.ERROR, "reader", "not found", "plug the ACR122U in, then run doctor again")


def check_moode(url: str) -> Result:
    fix = "check that moOde is started and that moode.url is right in the configuration"
    try:
        response = requests.get(url, params={"cmd": "get_volume"}, timeout=5)
        response.raise_for_status()
    except requests.RequestException as err:
        return Result(Level.ERROR, "moOde", str(err), fix)
    version = response.headers.get("X-Moode-Server-Ver")
    return Result(Level.OK, "moOde", f"answers (version {version})" if version else "answers")


def check_music_root(path: str) -> Result:
    if Path(path).is_dir():
        return Result(Level.OK, "music folder", path)
    fix = "set moode.music_root in /etc/nfc-moode/config.toml"
    return Result(Level.ERROR, "music folder", f"{path} not found", fix)


def check_mpc(host: str, port: int) -> Result:
    if not shutil.which("mpc"):
        return Result(Level.ERROR, "mpc", "not installed", "sudo apt install mpc")
    code, output = _run("mpc", "-h", host, "-p", str(port), "status")
    if code:
        return Result(Level.ERROR, "mpc", output, "restart MPD from the moOde System menu")
    return Result(Level.OK, "mpc", "connected to MPD")


def check_soloist(config: SoloistConfig, today: date | None = None) -> Result:
    """Soloist is optional: its problems are only warnings."""
    name = "Soloist"
    where = "Renderer Config in moOde"
    if not Path(config.binary).exists():
        return Result(Level.WARNING, name, "not installed", f"install it from {where}")
    _, version = _run(config.binary, "--version")
    expiry = _expiry(version)
    if expiry and (today or date.today()) >= expiry:
        return Result(Level.WARNING, name, f"expired on {expiry}", f"reinstall it from {where}")
    code, output = _run(config.binary, "ctl", "-D", config.data_dir, "now", "--json")
    if code == 2:
        return Result(Level.WARNING, name, "not running", f"turn it on in {where}")
    if code == 3:
        fix = "select the moOde Soloist device once in the Spotify app"
        return Result(Level.WARNING, name, "not connected", fix)
    if code:
        return Result(Level.WARNING, name, f"error {code}: {output}", f"restart it from {where}")
    return Result(Level.OK, name, f"running, expires on {expiry}" if expiry else "running")


def check_service() -> Result:
    code, state = _run("systemctl", "is-active", "nfc-moode.service")
    if code == 0:
        return Result(Level.OK, "service", "active")
    fix = "sudo systemctl enable --now nfc-moode, then: journalctl -u nfc-moode"
    return Result(Level.ERROR, "service", state or "inactive", fix)


def _expiry(version: str) -> date | None:
    # soloist 1.3.10.31 build 1793361706 (20261030) (g19412df6ea) (linux/x86_64)
    match = re.search(r"\((\d{8})\)", version)
    if not match:
        return None
    try:
        return datetime.strptime(match[1], "%Y%m%d").date() + SOLOIST_LIFETIME
    except ValueError:
        return None


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
