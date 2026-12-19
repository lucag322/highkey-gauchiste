#!/usr/bin/env python3
"""État unique des edits highkey-gauchiste : _claude/etat.json, une entrée par id.

Statuts, dans l'ordre : brief, apercu, a-refaire, valide, hd, programmee, publiee
(et brouillon : envoyée en brouillon TikTok par l'ancien bot ; retiree : écartée).
Champs : lot, figure, slug, style, son, statut, fichier (chemin depuis la racine du projet),
legende, hashtags, date, heure, maj ; une fois publiée (relevé du bot) : tiktok_id, vues, likes, commentaires, partages.

L'état de référence est sur hemma (VM labo, ~/Movies/highkey-gauchiste/_claude/etat.json, dossier
/srv/data/highkey de l'hôte), où tourne le bot Discord. Le même script sert des deux côtés :
- sur le serveur : lit et écrit le fichier (verrou + écriture atomique) ;
- sur le Mac : lit l'état du serveur (et en garde une copie locale, lue par accroche.py, menage.py),
  et envoie chaque modification au serveur, qui l'applique sous verrou. Serveur injoignable :
  lecture de la copie locale, écriture refusée (jamais deux états divergents).

Usage : etat.py voir [id]                      résumé par statut, ou l'entrée d'un id
        etat.py liste [statut ...]             une ligne par edit
        etat.py maj <id> champ=valeur [...]    crée ou met à jour (ex. statut=programmee)
        etat.py appliquer < patch.json         (interne) {id: {champ: valeur|null} | null}
Seul ce script écrit le fichier ; le bot passe par lui.
"""
import copy, fcntl, json, os, subprocess, sys, time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

RACINE = Path(os.environ.get("HIGHKEY_PROJET", Path.home() / "Movies/highkey-gauchiste"))
ETAT = RACINE / "_claude/etat.json"
STATUTS = ["brief", "apercu", "a-refaire", "valide", "hd", "brouillon", "programmee", "publiee", "retiree"]

# Mac : état sur le serveur, joint par l'hôte hemma (incus exec dans la VM labo, utilisateur dev).
DISTANT = sys.platform == "darwin" and not os.environ.get("HIGHKEY_LOCAL")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "hemma-ts",
       "incus", "exec", "labo", "--user", "1000", "--group", "1001", "--env", "HOME=/home/dev", "--",
       "python3", "/home/dev/Movies/highkey-gauchiste/_claude/outils/etat.py"]


def _distant(*args, entree=None):
    r = subprocess.run(SSH + list(args), input=entree, capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise RuntimeError(f"serveur highkey injoignable ou en erreur : {r.stderr.strip()[-300:]}")
    return r.stdout


def _copie_locale(etat):
    tmp = ETAT.with_suffix(".tmp")
    tmp.write_text(json.dumps(etat, ensure_ascii=False, indent=1, sort_keys=True))
    tmp.replace(ETAT)


def _lire_fichier():
    # Une lecture peut échouer pendant une écriture concurrente : on réessaie, jamais de {} par défaut.
    for essai in range(3):
        try:
            return json.loads(ETAT.read_text())
        except FileNotFoundError:
            return {}
        except OSError:
            if essai == 2:
                raise
            time.sleep(1)


def lire():
    if not DISTANT:
        return _lire_fichier()
    try:
        etat = json.loads(_distant("brut"))
    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
        print(f"etat.py : {e} ; copie locale lue", file=sys.stderr)
        return _lire_fichier()
    _copie_locale(etat)
    return etat


def _patch(avant, apres):
    """Différence champ par champ : {id: None} supprime l'edit, {id: {champ: None}} supprime le champ."""
    patch = {}
    for id in avant.keys() - apres.keys():
        patch[id] = None
    for id, e in apres.items():
        a = avant.get(id, {})
        d = {k: v for k, v in e.items() if a.get(k, object()) != v}
        d.update({k: None for k in a.keys() - e.keys()})
        if d:
            patch[id] = d
    return patch


def _appliquer(etat, patch):
    for id, d in patch.items():
        if d is None:
            etat.pop(id, None)
            continue
        e = etat.setdefault(id, {})
        for k, v in d.items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v


@contextmanager
def modifier():
    """Lit, laisse modifier, réécrit : un seul écrivain à la fois (sur le serveur)."""
    if DISTANT:
        avant = json.loads(_distant("brut"))
        apres = copy.deepcopy(avant)
        yield apres
        patch = _patch(avant, apres)
        if patch:
            _copie_locale(json.loads(_distant("appliquer", entree=json.dumps(patch, ensure_ascii=False))))
        synchroniser()
        return
    with open(ETAT.with_suffix(".lock"), "w") as verrou:
        fcntl.flock(verrou, fcntl.LOCK_EX)
        etat = _lire_fichier()
        yield etat
        tmp = ETAT.with_suffix(".tmp")
        tmp.write_text(json.dumps(etat, ensure_ascii=False, indent=1, sort_keys=True))
        tmp.replace(ETAT)


def synchroniser():
    """Mac, après chaque changement : envoie les nouvelles vidéos hd et l'avancement des lots au serveur
    (voir ~/.local/bin/highkey-sync). En arrière-plan, sans attendre."""
    script = Path.home() / ".local/bin/highkey-sync"
    if script.exists() and not os.environ.get("HIGHKEY_SANS_SYNC"):
        log = open(Path.home() / "Library/Logs/highkey-sync.log", "a")
        subprocess.Popen([str(script)], stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)


def maj(id, **champs):
    if champs.get("statut") and champs["statut"] not in STATUTS:
        raise ValueError(f"statut inconnu : {champs['statut']} (attendu : {', '.join(STATUTS)})")
    with modifier() as etat:
        etat.setdefault(id, {}).update(champs, maj=datetime.now().isoformat(timespec="seconds"))
        resultat = dict(etat[id])
    return resultat


def ligne(id, e):
    quand = f"{e['date']} {e.get('heure', '')}" if e.get("date") else ""
    return f"{id:5} {e.get('statut', '?'):10} {e.get('figure', ''):22} {e.get('style', ''):28} {quand}"


def main(args):
    if not args:
        sys.exit(__doc__)
    commande, reste = args[0], args[1:]
    if commande == "brut":
        print(json.dumps(lire(), ensure_ascii=False))
    elif commande == "appliquer" and not DISTANT:
        with modifier() as etat:
            _appliquer(etat, json.load(sys.stdin))
            print(json.dumps(etat, ensure_ascii=False))
    elif commande == "voir" and reste:
        print(json.dumps(lire().get(reste[0]), ensure_ascii=False, indent=1))
    elif commande == "voir":
        etat = lire()
        for s in STATUTS:
            ids = sorted(i for i, e in etat.items() if e.get("statut") == s)
            if ids:
                print(f"{s:10} {len(ids):3}  {' '.join(ids)}")
    elif commande == "liste":
        etat = lire()
        for id, e in sorted(etat.items(), key=lambda x: (x[1].get("date", "9"), x[1].get("heure", ""), x[0])):
            if not reste or e.get("statut") in reste:
                print(ligne(id, e))
    elif commande == "maj" and len(reste) >= 2:
        # compteurs (vues…) en nombres ; tiktok_id reste du texte (19 chiffres : le bot JS les arrondirait)
        champs = {k: int(v) if v.isdigit() and k != "tiktok_id" else v for k, v in (c.split("=", 1) for c in reste[1:])}
        print(ligne(reste[0], maj(reste[0], **champs)))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
