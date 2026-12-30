# nfc-moode

Place an NFC tag on the reader and the sound starts. Take it away and it pauses.

The application runs on a Raspberry Pi with [moOde audio](https://moodeaudio.org) and plays files, radio stations or Spotify.

| Situation | Result |
|---|---|
| Tag placed | Plays |
| Tag removed | Pauses, after about 1 second |
| Same content placed again before the end | Resumes at the same position |
| Same content placed again after the end | Restarts from the beginning |
| Another tag | The new sound replaces the previous one |
| End of a file, track or episode | Stops |
| Spotify album or playlist | Plays entirely |
| Unreadable tag or invalid content | Logs a message, the current sound goes on |

## Hardware

- Raspberry Pi running a Trixie release of moOde. Spotify needs moOde 10.3.8 or later.
- **ACR122U** USB NFC reader.
- **NTAG215** tags (504 bytes).

## Installation

On the Pi, over SSH:

```bash
sudo apt install -y git
git clone https://github.com/Vyko/tooge.git nfc-moode
cd nfc-moode
sudo ./install.sh
```

The script installs the system packages, blocks the `pn533_usb` and `pn533` kernel modules (they take over the reader), creates the service and runs a diagnosis. It does not change any moOde file.

**Update:** run `git pull`, then `sudo ./install.sh` again. Your configuration is kept.

**From the original script** (`/home/pi/nfc_moode.py`): just run `install.sh`. It replaces the service and renames the script to `nfc_moode.py.old`. Existing tags work unchanged.

**Uninstall:** `sudo ./uninstall.sh`, or `sudo ./uninstall.sh --purge` to remove the configuration too.

### Enable Spotify

1. In moOde, open **Renderer Config**, then install and turn on **Spotify Soloist**.
2. In the Spotify app, select the Soloist device of the Pi once.

## Writing a tag with NFC Tools

1. Open NFC Tools on your phone and go to the **Write** tab.
2. Choose **Add a record**, then **Text**.
3. Paste one of the contents below.
4. Choose **Write** and hold the tag against the phone.

```json
{"type": "file", "value": "OSDISK/Histoires/Les_Trois_Petits_Cochons_font_des_Pizzas.mp3"}
```

```json
{"type": "radio", "value": "Soma FM - Fluid"}
```

```json
{"type": "spotify", "value": "https://open.spotify.com/track/566U7bjbnK0I3RxObVVpA9"}
```

- **file**: path relative to `/var/lib/mpd/music`, as shown in the moOde library.
- **radio**: exact name of the station in moOde.
- **spotify**: share link of a track, album, playlist, artist, episode or show.

The curly quotes typed by phone keyboards are accepted around keys and values.

## Commands

| Command | Effect |
|---|---|
| `sudo nfc-moode doctor` | Checks the installation and tells how to fix each problem |
| `sudo nfc-moode read` | Shows the content of a tag |
| `sudo nfc-moode play '<json>'` | Plays a content without a tag |
| `nfc-moode run` | Main loop, started by the service |

`play` starts the sound and returns: it does not watch for the end, so a Spotify track started this way goes on with other tracks.

While the service is running, a tag placed for `read` is also played.

## Configuration

Everything is optional and set in `/etc/nfc-moode/config.toml`, where each option is described. After a change:

```bash
sudo systemctl restart nfc-moode
```

## Troubleshooting

Start with the diagnosis, then read the log:

```bash
sudo nfc-moode doctor
```

```bash
journalctl -u nfc-moode -f
```

| Message or symptom | Solution |
|---|---|
| `no NFC reader found` | Check the USB cable. The reader is found again once plugged in |
| `pn533 loaded` in `doctor` | Run `sudo modprobe -r pn533_usb pn533`, then plug the reader in again |
| `not found in the moOde library` | The path on the tag is wrong: check the case and accents |
| `Is the moOde library up to date?` | Update the library in moOde |
| `Soloist is not running` | Turn it on in Renderer Config. Reinstall it if it has expired |
| `Soloist refused ...` | Select the device once in the Spotify app |
| `invalid JSON` | Write the tag again from one of the examples above |

## Limits

- **Soloist expires 90 days after Spotify built it.** moOde then refuses to start it and it must be reinstalled. `doctor` shows the date.
- **Changing track from the phone** while a track tag is on the reader: the new track goes on. The application tells this apart from a normal end by the time left. It can be wrong if you change track in the last 3 seconds (playback stops), or skip forward very close to the end (Spotify goes on with other tracks). See `end_margin`.
- **Album or playlist:** if you start something else from the phone, placing the tag again resumes that other playback.
- **End of a file:** the application sets the `single once` mode of MPD during playback, then restores your setting. If the service is stopped meanwhile, the mode stays on until the end of the song.
- **moOde option that resumes MPD after Soloist:** it can start music again when leaving Spotify. Turn it off if that bothers you.
- moOde takes a file path containing `RADIO` or `http` for a radio station.

## Why the service runs as root

For simplicity: root can access the reader without further setup. A dedicated user is possible, since Soloist also answers to an unprivileged user. It would need a polkit rule giving that user access to `pcscd`.

## Development

```bash
python3 -m venv --system-site-packages .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/ruff check . && .venv/bin/mypy && .venv/bin/python -m pytest -n 4
```

The integration tests use a real MPD (`mpd` and `mpc` packages) and are skipped without it. No test needs hardware. The checks to run on the Pi are listed, in French, in [docs/tests-materiel.md](docs/tests-materiel.md).

To add a tag type, write a `Player` class (`src/nfc_moode/players/base.py`) and register it in `build_players`. The loop does not change.

## License

MIT
