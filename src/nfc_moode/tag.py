"""The JSON content of a tag."""

import json
import re
from dataclasses import dataclass

_SPOTIFY_LINK = re.compile(
    r"\b(track|album|playlist|artist|episode|show)[/:]([A-Za-z0-9]{22})(?![A-Za-z0-9])"
)


class TagError(Exception):
    """The tag content is not usable."""


@dataclass(frozen=True)
class Tag:
    kind: str
    value: str

    def __str__(self) -> str:
        return f"{self.kind} '{self.value}'"


def parse_tag(text: str) -> Tag:
    try:
        data = json.loads(text)
    except ValueError:
        # Phone keyboards sometimes replace straight quotes
        try:
            data = json.loads(re.sub("[\u201c\u201d\u201e]", '"', text))
        except ValueError as err:
            raise TagError(f"invalid JSON ({err}): {text!r}") from err
    if not isinstance(data, dict):
        raise TagError(f"expected a JSON object: {text!r}")
    kind, value = data.get("type"), data.get("value")
    if not isinstance(kind, str) or not kind:
        raise TagError(f"missing or invalid type: {text!r}")
    if not isinstance(value, str) or not value.strip():
        raise TagError("value is empty or not text")
    return Tag(kind, value.strip())


def spotify_uri(link: str) -> str:
    match = _SPOTIFY_LINK.search(link)
    if not match:
        raise TagError(f"unrecognized Spotify link: {link}")
    return f"spotify:{match[1]}:{match[2]}"
