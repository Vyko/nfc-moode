import pytest

from nfc_moode.tag import Tag, TagError, parse_tag, spotify_uri

ID = "566U7bjbnK0I3RxObVVpA9"


def test_valid() -> None:
    assert parse_tag('{"type": "file", "value": " a/b.mp3 "}') == Tag("file", "a/b.mp3")


def test_curly_quotes_around_keys() -> None:
    assert parse_tag("{“type”: “radio”, “value”: “Fluid”}") == Tag("radio", "Fluid")


def test_curly_quotes_inside_a_valid_value_are_kept() -> None:
    assert parse_tag('{"type": "file", "value": "“a”.mp3"}').value == "“a”.mp3"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "hello",
        "[]",
        "null",
        "{}",
        '{"type": "file"}',
        '{"type": 1, "value": "x"}',
        '{"type": "file", "value": "  "}',
        '{"type": "file", "value": 3}',
    ],
)
def test_invalid(text: str) -> None:
    with pytest.raises(TagError):
        parse_tag(text)


@pytest.mark.parametrize("kind", ["track", "album", "playlist", "artist", "episode", "show"])
def test_spotify_links(kind: str) -> None:
    expected = f"spotify:{kind}:{ID}"
    assert spotify_uri(f"https://open.spotify.com/{kind}/{ID}") == expected
    assert spotify_uri(f"https://open.spotify.com/intl-fr/{kind}/{ID}?si=abc") == expected
    assert spotify_uri(expected) == expected


@pytest.mark.parametrize(
    "link", ["", "https://spotify.link/abc", f"spotify:user:{ID}", f"spotify:track:{ID}x"]
)
def test_bad_spotify_links(link: str) -> None:
    with pytest.raises(TagError):
        spotify_uri(link)
