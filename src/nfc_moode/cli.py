"""Command line entry point."""

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from .clock import Clock, SystemClock
from .config import Config, ConfigError, load_config
from .doctor import report, run_checks
from .loop import Loop
from .players import PlayerError, build_players
from .reader import PcscReader, ReaderUnavailable, TagReader, TagReadError
from .tag import TagError, parse_tag


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        config = load_config(args.config)
    except ConfigError as err:
        print(f"Configuration error: {err}", file=sys.stderr)
        return 2
    # journalctl already adds the date
    logging.basicConfig(
        level="DEBUG" if args.verbose else config.log.level,
        format="%(levelname)s: %(message)s",
        stream=sys.stderr,
    )
    logging.getLogger("urllib3").setLevel(logging.INFO)
    clock = SystemClock()
    try:
        match args.command:
            case "run":
                reader = PcscReader(config.reader.name)
                Loop(reader, build_players(config, clock), clock, config.reader).run()
            case "play":
                return play(config, clock, args.json)
            case "read":
                return read(PcscReader(config.reader.name), clock, args.timeout)
            case "doctor":
                return report(run_checks(config))
    except KeyboardInterrupt:
        return 130
    return 0


def play(config: Config, clock: Clock, text: str) -> int:
    players = build_players(config, clock)
    try:
        tag = parse_tag(text)
        if tag.kind not in players:
            raise TagError(f"unknown type '{tag.kind}' (known types: {', '.join(players)})")
        players[tag.kind].play(tag.value)
    except (TagError, PlayerError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    return 0


def read(reader: TagReader, clock: Clock, timeout: float) -> int:
    print("Place a tag on the reader...")
    end = clock.monotonic() + timeout
    problem = "no tag found"
    while clock.monotonic() < end:
        try:
            reading = reader.poll(None)
        except ReaderUnavailable as err:
            print(f"Error: {err}", file=sys.stderr)
            return 1
        except TagReadError as err:
            problem = f"unreadable tag {err.uid}: {err}"
            reading = None
        if reading is None:
            clock.sleep(0.3)
            continue
        print(f"UID:     {reading.uid}")
        if reading.text is None:
            print(f"Error: {reading.error}", file=sys.stderr)
            return 1
        print(f"Content: {reading.text}")
        try:
            print(f"Valid:   {parse_tag(reading.text)}")
        except TagError as err:
            print(f"Error: {err}", file=sys.stderr)
            return 1
        return 0
    print(f"Error: {problem}", file=sys.stderr)
    return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nfc-moode", description="Play sounds from NFC tags")
    parser.add_argument("--config", type=Path, help="default: /etc/nfc-moode/config.toml")
    parser.add_argument("-v", "--verbose", action="store_true", help="log at DEBUG level")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run", help="watch the reader (used by the service)")
    play_parser = commands.add_parser("play", help="play a tag content without a tag")
    play_parser.add_argument(
        "json", help='such as \'{"type": "radio", "value": "Soma FM - Fluid"}\''
    )
    read_parser = commands.add_parser("read", help="show the content of a tag")
    read_parser.add_argument("--timeout", type=float, default=30.0, help="seconds (default: 30)")
    commands.add_parser("doctor", help="check the installation")
    return parser


if __name__ == "__main__":
    sys.exit(main())
