# Tests à faire sur le Pi

Les tests automatiques simulent le lecteur, moOde et Soloist. Cette liste couvre ce qu'ils ne prouvent pas.

Garde le journal ouvert pendant les tests :

```bash
journalctl -u nfc-moode -f
```

## Installation

- [ ] `sudo ./install.sh` se termine sans erreur et l'ancien script devient `/home/pi/nfc_moode.py.old`.
- [ ] `sudo nfc-moode doctor` n'affiche aucun `FAIL`.
- [ ] Après un redémarrage du Pi, une puce joue sans intervention.

## Lecteur

- [ ] `sudo nfc-moode read` affiche le contenu d'une puce NTAG215.
- [ ] Une puce avec un texte long (plus de 255 caractères) est lue.
- [ ] Une puce vierge donne un message clair et le son en cours continue.
- [ ] Débranche le lecteur pendant une lecture : pause. Rebranche-le, puce posée : reprise sans relancer le service.
- [ ] `sudo systemctl restart pcscd.service` : les puces marchent encore ensuite.

## Fichiers et radios

- [ ] Fichier : lecture, pause au retrait, reprise au même endroit.
- [ ] Fin d'un fichier avec d'autres morceaux dans la file : arrêt. Puce reposée : relance du début.
- [ ] Radio : lecture, pause, reprise.
- [ ] Retire une puce fichier en cours de lecture, puis lance un album dans moOde : il ne s'arrête pas après un morceau.

## Spotify

- [ ] Titre : joue sur le Pi, même si le téléphone était l'appareil actif.
- [ ] Fin d'un titre : arrêt, sans enchaînement audible gênant.
- [ ] Album : passe au titre suivant.
- [ ] Change de titre depuis le téléphone au milieu d'un titre : le nouveau continue.
- [ ] Passage d'une puce Spotify à une puce fichier, puis l'inverse : le son sort et le volume est correct.
- [ ] Soloist désactivé dans moOde : message clair, fichiers et radios marchent toujours.
