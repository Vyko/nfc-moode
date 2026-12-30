#!/usr/bin/env python3
"""Lit une puce NTAG215 (ACR122U) et pilote moOde.

La puce contient un enregistrement Texte en JSON :
  {"type": "file",    "value": "SDCARD/sons/ding.mp3"}
  {"type": "radio",   "value": "Soma FM - Fluid"}
  {"type": "spotify", "value": "https://open.spotify.com/album/..."}

Puce posee   -> lecture       Puce retiree -> pause
Meme puce reposee -> reprise, ou relance si le son etait termine

Spotify passe par Spotify Soloist, a activer dans Renderer Config (moOde 10.3.8+).

Commandes :
  nfc_moode.py                   boucle de lecture des puces
  nfc_moode.py --play '<json>'   joue sans puce ni lecteur, pour tester
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

import requests

MOODE = "http://localhost/command/"
MPD_ROOT = "/var/lib/mpd/music"
SOLOIST = ["/usr/local/bin/soloist", "ctl", "-D", "/var/local/www/soloist_data"]
INTERVAL = 0.3      # secondes entre deux lectures
MISSES = 3          # lectures ratees avant de conclure au retrait
URI_PREFIX = {0: "", 1: "http://www.", 2: "https://www.", 3: "http://", 4: "https://"}


def log(*args):
    print(*args, flush=True)


def parse_ndef(msg):
    """Renvoie le contenu du premier enregistrement Texte ou URL, sinon None."""
    i = 0
    while i + 3 <= len(msg):
        head, tlen = msg[i], msg[i + 1]
        i += 2
        if head & 0x10:
            plen, i = msg[i], i + 1
        else:
            plen, i = int.from_bytes(msg[i:i + 4], "big"), i + 4
        idlen = 0
        if head & 0x08:
            idlen, i = msg[i], i + 1
        rtype = msg[i:i + tlen]
        i += tlen + idlen
        data = msg[i:i + plen]
        i += plen
        if head & 0x07 == 1 and data:
            if rtype == b"T":
                enc = "utf-16" if data[0] & 0x80 else "utf-8"
                return data[1 + (data[0] & 0x3F):].decode(enc).strip()
            if rtype == b"U":
                return URI_PREFIX.get(data[0], "") + data[1:].decode("utf-8")
        if head & 0x40:
            break
    return None


def read_text(read16):
    """read16(page) renvoie 16 octets. La memoire utilisateur commence page 4."""
    buf = bytearray()

    def need(n):
        while len(buf) < n:
            buf.extend(read16(4 + len(buf) // 4))

    i = 0
    while i < 504:
        need(i + 4)
        tag = buf[i]
        if tag == 0x00:
            i += 1
            continue
        if tag == 0xFE:
            return None
        size, start = buf[i + 1], i + 2
        if size == 0xFF:
            size, start = int.from_bytes(buf[i + 2:i + 4], "big"), i + 4
        if tag == 0x03:
            if start + size > 504:
                return None
            need(start + size)
            return parse_ndef(bytes(buf[start:start + size]))
        i = start + size
    return None


def apdu(conn, cmd):
    data, sw1, _ = conn.transmit(cmd)
    if sw1 != 0x90:
        raise IOError("lecture refusee")
    return bytes(data)


def mpc(*args):
    res = subprocess.run(["mpc", *args], capture_output=True, text=True)
    if res.returncode:
        log("Erreur mpc :", res.stderr.strip())
    return res.stdout.strip()


def current_file():
    return mpc("-f", "%file%", "current")


class PlayError(Exception):
    """Erreur a afficher telle quelle."""


# ---------- Contenu de la puce ----------

def parse_tag(text):
    """Renvoie (type, valeur) ou leve PlayError."""
    # Les claviers de telephone remplacent parfois les guillemets droits
    straight = re.sub("[\u201c\u201d\u201e]", '"', text)
    try:
        try:
            data = json.loads(text)
        except ValueError:
            data = json.loads(straight)
    except ValueError as err:
        raise PlayError(f"JSON invalide ({err}) : {text}")
    kind = data.get("type") if isinstance(data, dict) else None
    value = data.get("value") if isinstance(data, dict) else None
    if not isinstance(kind, str) or kind not in PLAYERS:
        raise PlayError(f"type inconnu : {kind!r}")
    if not isinstance(value, str) or not value.strip():
        raise PlayError("value est vide ou n'est pas du texte")
    return kind, value.strip()


# ---------- Fichiers et radios (MPD / moOde) ----------

class MoodePlayer:
    def __init__(self, radio):
        self.radio = radio
        self.playing = None     # fichier lance, selon MPD

    def path(self, value):
        if not self.radio or value.startswith(("http://", "https://")):
            return value
        value = value.removeprefix("RADIO/").removesuffix(".pls")
        return f"RADIO/{value}.pls"

    def play(self, value):
        item = self.path(value)
        if "://" not in item and not os.path.exists(os.path.join(MPD_ROOT, item)):
            raise PlayError(f"introuvable dans moOde : {item}")
        SPOTIFY.release()       # libere la sortie audio
        r = requests.get(MOODE, params={"cmd": f"play_item {item}"}, timeout=5)
        log("moOde :", r.text.strip())
        self.after_start()
        self.playing = current_file()

    def after_start(self):
        # Un fichier s'arrete a la fin ; une radio n'a pas de fin
        mpc("-q", "single", "off" if self.radio else "once")

    def pause(self):
        mpc("-q", "pause")

    def resume(self, value):
        if self.playing and "[paused]" in mpc("status") and current_file() == self.playing:
            self.after_start()
            mpc("-q", "play")
        else:
            self.play(value)

    def tick(self):
        pass                    # MPD s'arrete seul a la fin du fichier


# ---------- Spotify (Soloist) ----------

def spotify_uri(link):
    m = re.search(r"\b(track|album|playlist|artist|episode|show)[/:]([A-Za-z0-9]{22})\b", link)
    if not m:
        raise PlayError(f"lien Spotify non reconnu : {link}")
    return f"spotify:{m[1]}:{m[2]}"


def soloist(*args):
    try:
        res = subprocess.run([*SOLOIST, *args], capture_output=True, text=True, timeout=10)
    except FileNotFoundError:
        raise PlayError("Soloist n'est pas installe (Renderer Config de moOde)")
    except subprocess.TimeoutExpired:
        raise PlayError("Soloist ne repond pas")
    if res.returncode == 2:
        raise PlayError("Soloist ne tourne pas : active-le dans Renderer Config de moOde")
    if res.returncode:
        detail = (res.stderr or res.stdout).strip()
        raise PlayError(f"Soloist a refuse '{args[0]}' : {detail}. S'il n'est pas "
                        "connecte, selectionne-le une fois dans l'appli Spotify")
    return res.stdout


def wait_for(test, timeout):
    end = time.time() + timeout
    while not (ok := test()) and time.time() < end:
        time.sleep(0.2)
    return ok


def audio_closed():
    for path in glob.glob("/proc/asound/card*/pcm*p/sub*/hw_params"):
        with open(path) as f:
            if f.read().strip() != "closed":
                return False
    return True


class SpotifyPlayer:
    def __init__(self):
        self.track = None       # titre seul en cours, a arreter a la fin
        self.paused = False     # mis en pause par le script avant la fin
        self.next_check = 0

    @staticmethod
    def state():
        data = json.loads(soloist("now", "--json"))
        item = data.get("item") or {}
        playback = (item.get("decorations") or {}).get("playback") or {}
        pos = data.get("position") or {}
        left = None
        if playback.get("duration_ms") and pos.get("position_ms") is not None:
            left = (playback["duration_ms"] - pos["position_ms"]) / 1000
            if data.get("status") == "playing" and pos.get("timestamp_ms"):
                left -= max(0, time.time() - pos["timestamp_ms"] / 1000)
        return {"active": bool(data.get("is_active")), "uri": item.get("uri"),
                "playing": data.get("status") in ("playing", "buffering"), "left": left}

    def play(self, value):
        uri = spotify_uri(value)
        self.track, self.paused = None, False
        mpc("-q", "stop")       # libere la sortie audio
        if not self.state()["active"]:
            # Sans cela, la lecture partirait sur l'appareil Spotify en cours
            soloist("activate")
            if not wait_for(lambda: self.state()["active"], 5):
                raise PlayError("Soloist n'a pas pris la main sur Spotify")
        before = self.state()["uri"]
        soloist("play", uri)

        def started():
            now = self.state()
            return now["playing"] and now["uri"] and (now["uri"] == uri or now["uri"] != before)

        if not wait_for(started, 5) and not self.state()["playing"]:
            raise PlayError(f"Soloist n'a pas lance {uri}")
        log("Spotify :", uri)
        if uri.split(":")[1] in ("track", "episode"):
            # Spotify peut jouer une autre edition du titre : on suit celle-ci
            self.track = self.state()["uri"]
        self.next_check = 0

    def tick(self):
        """Arrete un titre seul a la fin, sinon Spotify enchaine sur un autre."""
        if not self.track or time.time() < self.next_check:
            return
        now = self.state()
        if now["uri"] and now["uri"] != self.track:
            self.track = None
            if now["active"] and now["playing"]:
                soloist("pause")
                log("Fin du titre Spotify")
            return
        left = 5 if now["left"] is None else now["left"]
        self.next_check = time.time() + min(max(left, 0.2), 5)

    def pause(self):
        self.tick()
        now = self.state()
        if now["active"] and now["playing"]:
            soloist("pause")
            self.paused = True

    def resume(self, value):
        if self.paused and self.state()["active"]:
            soloist("play")
            self.paused, self.next_check = False, 0
        else:
            self.play(value)

    def release(self):
        """Rend la sortie audio a moOde, meme si Spotify a ete lance du telephone."""
        self.track, self.paused = None, False
        try:
            if not self.state()["active"]:
                return
            soloist("deactivate")
            wait_for(lambda: not self.state()["active"], 3)
            wait_for(audio_closed, 3)
        except PlayError:
            pass                # Soloist absent ou arrete : rien a liberer


SPOTIFY = SpotifyPlayer()
PLAYERS = {"file": MoodePlayer(False), "radio": MoodePlayer(True), "spotify": SPOTIFY}


# ---------- Boucle principale ----------

def attempt(action, *args):
    try:
        action(*args)
        return True
    except PlayError as err:
        log("Erreur :", err)
    except (requests.RequestException, ValueError) as err:
        log("Erreur reseau ou reponse inattendue :", err)
    return False


def main():
    from smartcard.System import readers

    while not (found := readers()):
        log("Aucun lecteur, nouvel essai...")
        time.sleep(3)
    log("Lecteur :", found[0])

    present = None          # UID de la puce posee
    active = None           # (type, valeur) de la puce posee, si elle joue
    last = None             # (type, valeur) de la derniere lecture reussie
    misses = 0
    while True:
        uid = text = None
        conn = found[0].createConnection()
        try:
            conn.connect()
            uid = apdu(conn, [0xFF, 0xCA, 0, 0, 0]).hex()
            if uid != present:
                text = read_text(lambda p: apdu(conn, [0xFF, 0xB0, 0, p, 16]))
        except Exception:
            # Puce absente, ou retiree pendant la lecture : on reessaie
            uid = None
        finally:
            try:
                conn.disconnect()
            except Exception:
                pass

        if uid is None:
            misses += 1
            if present and misses >= MISSES:
                present = None
                if active:
                    log("Puce retiree : pause")
                    attempt(PLAYERS[active[0]].pause)
                    active = None
        else:
            misses = 0
            if uid != present:
                present, active = uid, None
                log("Puce", uid, ":", text)
                try:
                    tag = parse_tag(text or "")
                except PlayError as err:
                    log("Erreur :", err)
                else:
                    player = PLAYERS[tag[0]]
                    if attempt(player.resume if tag == last else player.play, tag[1]):
                        active = last = tag
            elif active:
                attempt(PLAYERS[active[0]].tick)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--play":
        try:
            wanted = parse_tag(sys.argv[2])
        except PlayError as error:
            sys.exit(f"Erreur : {error}")
        sys.exit(not attempt(PLAYERS[wanted[0]].play, wanted[1]))
    elif len(sys.argv) == 1:
        main()
    else:
        sys.exit(__doc__)
