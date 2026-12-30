# nfc-moode

Pose une puce NFC sur le lecteur, le son démarre. Retire-la, il se met en pause.

L'application tourne sur un Raspberry Pi sous [moOde audio](https://moodeaudio.org) et joue des fichiers, des radios ou Spotify.

| Situation | Résultat |
|---|---|
| Puce posée | Lecture |
| Puce retirée | Pause, après environ 1 seconde |
| Même contenu reposé avant la fin | Reprise au même endroit |
| Même contenu reposé après la fin | Relance du début |
| Autre puce | Le nouveau son remplace l'ancien |
| Fin d'un fichier, d'un titre ou d'un épisode | Arrêt |
| Album ou playlist Spotify | Tout est joué |
| Puce illisible ou contenu invalide | Message dans le journal, le son en cours continue |

## Matériel

- Raspberry Pi sous moOde, version Trixie. Spotify demande moOde 10.3.8 ou plus récent.
- Lecteur NFC USB **ACR122U**.
- Puces **NTAG215** (504 octets).

## Installation

Sur le Pi, en SSH :

```bash
sudo apt install -y git
git clone https://github.com/Vyko/tooge.git nfc-moode
cd nfc-moode
sudo ./install.sh
```

Le script installe les paquets système, bloque les modules noyau `pn533_usb` et `pn533` (ils monopolisent le lecteur), crée le service et lance un diagnostic. Il ne modifie aucun fichier de moOde.

**Mise à jour :** `git pull`, puis relance `sudo ./install.sh`. Ta configuration est conservée.

**Depuis l'ancienne version** (`/home/pi/nfc_moode.py`) : lance simplement `install.sh`. Il remplace le service et renomme l'ancien script en `nfc_moode.py.old`. Les puces déjà écrites marchent sans changement. Si tu as gardé un fichier `nfc_spotify.json` de l'ancienne solution, tu peux le supprimer.

**Désinstallation :** `sudo ./uninstall.sh`, ou `sudo ./uninstall.sh --purge` pour supprimer aussi la configuration.

### Activer Spotify

1. Dans moOde, ouvre **Renderer Config** et installe puis active **Spotify Soloist**.
2. Dans l'appli Spotify, sélectionne une fois l'appareil Soloist du Pi.

## Écrire une puce avec NFC Tools

1. Ouvre NFC Tools sur ton téléphone, onglet **Écrire**.
2. **Ajouter un enregistrement**, puis **Texte**.
3. Colle un des contenus ci-dessous.
4. **Écrire**, puis approche la puce.

```json
{"type": "file", "value": "OSDISK/Histoires/Les_Trois_Petits_Cochons_font_des_Pizzas.mp3"}
```

```json
{"type": "radio", "value": "Soma FM - Fluid"}
```

```json
{"type": "spotify", "value": "https://open.spotify.com/track/566U7bjbnK0I3RxObVVpA9"}
```

- **file** : chemin relatif à `/var/lib/mpd/music`, tel qu'il apparaît dans la bibliothèque de moOde.
- **radio** : nom exact de la station dans moOde.
- **spotify** : lien de partage d'un titre, album, playlist, artiste, épisode ou podcast.

Les guillemets courbes des claviers de téléphone sont acceptés autour des clés et des valeurs.

## Commandes

| Commande | Effet |
|---|---|
| `sudo nfc-moode doctor` | Vérifie l'installation et donne la correction de chaque problème |
| `sudo nfc-moode read` | Affiche le contenu d'une puce |
| `sudo nfc-moode play '<json>'` | Joue un contenu sans puce |
| `nfc-moode run` | Boucle principale, lancée par le service |

`play` lance le son et rend la main : la fin n'est pas surveillée. Un titre Spotify lancé ainsi enchaîne donc sur d'autres.

Pendant que le service tourne, une puce posée pour `read` est aussi jouée.

## Configuration

Tout est facultatif et se règle dans `/etc/nfc-moode/config.toml`, où chaque option est commentée. Après une modification :

```bash
sudo systemctl restart nfc-moode
```

## Dépannage

Commence par le diagnostic, puis lis le journal :

```bash
sudo nfc-moode doctor
```

```bash
journalctl -u nfc-moode -f
```

| Message ou symptôme | Solution |
|---|---|
| `no NFC reader found` | Vérifie le câble USB. Le lecteur est retrouvé tout seul une fois rebranché |
| `pn533 loaded` dans `doctor` | `sudo modprobe -r pn533_usb pn533`, puis rebranche le lecteur |
| `not found in the moOde library` | Le chemin écrit sur la puce est faux : vérifie majuscules et accents |
| `Is the moOde library up to date?` | Mets à jour la bibliothèque dans moOde |
| `Soloist is not running` | Active-le dans Renderer Config. S'il a expiré, réinstalle-le |
| `Soloist refused ...` | Sélectionne l'appareil une fois dans l'appli Spotify |
| `invalid JSON` | Réécris la puce en partant d'un exemple ci-dessus |

## Limites

- **Soloist expire 90 jours après sa compilation** par Spotify. moOde refuse alors de le lancer, il faut le réinstaller. `doctor` affiche la date.
- **Changement de titre depuis le téléphone** pendant qu'une puce de titre est posée : le nouveau titre continue. L'application le distingue d'une fin normale grâce au temps restant. Elle peut se tromper si tu changes de titre dans les 3 dernières secondes (la lecture s'arrête), ou si tu avances tout près de la fin (l'enchaînement continue). Voir `end_margin`.
- **Album ou playlist** : si tu lances autre chose depuis le téléphone, reposer la puce reprend cette autre lecture.
- **Fin d'un fichier** : l'application active le mode `single once` de MPD pendant la lecture, puis rétablit ton réglage. Si le service est arrêté pendant ce temps, le mode reste actif jusqu'à la fin du morceau.
- **Option de moOde qui relance MPD après Soloist** : elle peut faire repartir une musique quand on quitte Spotify. Désactive-la si cela te gêne.
- Un chemin de fichier contenant `RADIO` ou `http` est pris pour une radio par moOde.

## Pourquoi le service tourne en root

C'est un choix de simplicité : root accède au lecteur sans réglage supplémentaire. Un utilisateur dédié est possible, car Soloist répond aussi à un utilisateur sans droits. Il faudrait ajouter une règle polkit qui autorise cet utilisateur à accéder à `pcscd`.

## Développement

```bash
python3 -m venv --system-site-packages .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/ruff check . && .venv/bin/mypy && .venv/bin/python -m pytest -n 4
```

Les tests d'intégration utilisent un vrai MPD (paquets `mpd` et `mpc`) et sont ignorés s'il est absent. Aucun test ne demande de matériel. Les vérifications à faire sur le Pi sont dans [docs/tests-materiel.md](docs/tests-materiel.md).

Pour ajouter un type de puce, écris une classe `Player` (`src/nfc_moode/players/base.py`) et déclare-la dans `build_players`. La boucle ne change pas.

Le script d'origine est conservé dans `legacy/`.

## Licence

MIT
