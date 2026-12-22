#!/usr/bin/env python3
"""@highkey.gauchiste on hemma: the posting queue for the Hemma app, slot reminders, cleanup of final videos.

Runs on the hemma host (container highkey-service, see start.sh), next to the data: /data is
/srv/usb/highkey (etat.json written only through _claude/outils/etat.py, final videos in videos/).

HTTP API, reached only by hemma-app from the cerveau VM (lib/highkey.mjs, page poster.html):
- GET  /file            the videos to post: edits in statut `hd` whose file is in videos/, oldest slot first;
                        and `jour`, today's slots for the app's dashboard: posted ones, then the next in the queue
- GET  /lot             for the next lot (hemma-app lib/lot.mjs): how many videos wait, and every edit made
- GET  /videos/<nom>    the full-quality file (byte ranges for the phone's player)
- POST /poste {id}      Luca posted it: statut `publiee`, date and heure = now (Paris). The Discord bot's
                        TikTok reading then attaches tiktok_id and the counters, matched on the caption.

Every minute:
- 10 min before each daily slot (CRENEAUX, Paris time), if a video waits: a message in the Hemma app
  (feed + push that opens the page). Skipped during electoral silence.
- videos of finished edits (programmee, publiee, brouillon, retiree) go to corbeille/<day>/, emptied after 7 days.
"""
import datetime as dt
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(os.environ.get("HIGHKEY_DATA", "/data"))
VIDEOS = DATA / "videos"
CORBEILLE = DATA / "corbeille"
ENVOYES = DATA / "rappels-envoyes.json"
NOTIF_URL = os.environ.get("APP_NOTIF_URL", "http://10.196.242.159:8460/api/notif")
NOTIF_TOKEN = os.environ.get("APP_NOTIF_TOKEN", "")
PAGE = os.environ.get("PAGE_URL", "https://hemma.tailce7a1d.ts.net:8447/poster.html")
ADRESSE = os.environ.get("ADRESSE", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))
PARIS = ZoneInfo("Europe/Paris")
CRENEAUX = ["12:30", "17:30", "20:00", "22:30"]
AVANCE = dt.timedelta(minutes=10)
RETARD = dt.timedelta(minutes=30)   # a late restart still reminds, up to 30 min after the slot
FINIS = {"programmee", "publiee", "brouillon", "retiree"}
GARDE_CORBEILLE = 7                 # days

# etat.py is the only writer of the state (lock + atomic write); here it runs on the server side.
os.environ["HIGHKEY_PROJET"] = str(DATA)
sys.path.insert(0, str(DATA / "_claude/outils"))


def lire(path, defaut):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return defaut


def ecrire(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    tmp.replace(path)


def file_attente(etat):
    """Edits ready to post, the oldest planned slot first, then those never planned."""
    videos = []
    for id_, e in etat.items():
        nom = Path(e.get("fichier") or "").name
        if e.get("statut") != "hd" or not nom or not (VIDEOS / nom).is_file():
            continue
        videos.append({
            "id": id_, "nom": nom, "taille": (VIDEOS / nom).stat().st_size,
            "figure": e.get("figure", ""), "style": e.get("style", ""), "son": e.get("son", ""),
            "legende": "\n\n".join(x for x in (e.get("legende"), e.get("hashtags")) if x),
            "prevue": f"{e.get('date', '')} {e.get('heure', '')}".strip(),
        })
    return sorted(videos, key=lambda v: (v["prevue"] or "9", v["id"]))


def jour(etat, maintenant):
    """Today's slots: those already taken by a video posted today (in posting order), then the next of the queue."""
    aujourdhui = maintenant.strftime("%Y-%m-%d")
    postees = sorted((e.get("heure", ""), id_, e.get("figure", "")) for id_, e in etat.items()
                     if e.get("statut") == "publiee" and e.get("date") == aujourdhui)
    suite = iter(file_attente(etat))
    lignes = []
    for i, heure in enumerate(CRENEAUX):
        if i < len(postees):
            lignes.append({"heure": heure, "id": postees[i][1], "figure": postees[i][2], "fait": True})
        elif (v := next(suite, None)):
            lignes.append({"heure": heure, "id": v["id"], "figure": v["figure"], "fait": False})
    return lignes


def reponse_file():
    etat = lire(DATA / "etat.json", {})
    return {"videos": file_attente(etat), "jour": jour(etat, dt.datetime.now(PARIS))}


def reponse_lot():
    etat = lire(DATA / "etat.json", {})
    champs = ("figure", "style", "son", "statut", "date", "heure", "vues", "maj")
    return {"attente": len(file_attente(etat)),
            "edits": [{"id": id_, **{c: e[c] for c in champs if e.get(c) is not None}} for id_, e in etat.items()]}


def marquer_postee(id_):
    import etat as etat_py
    if lire(DATA / "etat.json", {}).get(id_, {}).get("statut") != "hd":
        return None
    maintenant = dt.datetime.now(PARIS)
    return etat_py.maj(id_, statut="publiee", date=maintenant.strftime("%Y-%m-%d"), heure=maintenant.strftime("%H:%M"))


class Api(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def json(self, code, obj):
        corps = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_GET(self):
        if self.path == "/file":
            return self.json(200, reponse_file())
        if self.path == "/lot":
            return self.json(200, reponse_lot())
        m = re.fullmatch(r"/videos/([\w.-]+\.mp4)", self.path)
        if not m or not (VIDEOS / m[1]).is_file():
            return self.json(404, {"error": "introuvable"})
        chemin = VIDEOS / m[1]
        taille = chemin.stat().st_size
        debut, fin, code = 0, taille - 1, 200
        r = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if r and (r[1] or r[2]):
            if r[1]:
                debut, fin = int(r[1]), min(int(r[2]), taille - 1) if r[2] else taille - 1
            else:
                debut = max(taille - int(r[2]), 0)
            if debut > fin:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{taille}")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(fin - debut + 1))
        if code == 206:
            self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
        self.end_headers()
        with open(chemin, "rb") as f:
            f.seek(debut)
            reste = fin - debut + 1
            while reste > 0:
                bloc = f.read(min(1 << 20, reste))
                if not bloc:
                    break
                try:
                    self.wfile.write(bloc)
                except (BrokenPipeError, ConnectionResetError):
                    return
                reste -= len(bloc)

    def do_POST(self):
        corps = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096))
        if self.path != "/poste":
            return self.json(404, {"error": "introuvable"})
        try:
            id_ = json.loads(corps or b"{}").get("id")
        except json.JSONDecodeError:
            id_ = None
        if not isinstance(id_, str) or not id_:
            return self.json(400, {"error": "id manquant"})
        try:
            fait = marquer_postee(id_)
        except Exception as err:    # state not writable: said to Luca, nothing half done
            print(f"poste {id_} : {err}", file=sys.stderr, flush=True)
            return self.json(500, {"error": "état non modifié"})
        if fait is None:
            return self.json(409, {"error": "pas dans la file"})
        print(f"postée : {id_}", flush=True)
        self.json(200, {"ok": True, **reponse_file()})


def notifier(texte):
    data = json.dumps({"text": texte, "source": "highkey"}).encode()
    req = urllib.request.Request(NOTIF_URL, data=data, headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {NOTIF_TOKEN}"})
    urllib.request.urlopen(req, timeout=20).read()


def silence(instant):
    """Electoral silence (art. L49): from 0 h Paris the day before the first vote day
    until the end of the last vote day."""
    for tour in lire(DATA / "elections.json", {}).get("tours", []):
        jours = sorted(tour["jours"])
        debut = dt.datetime.fromisoformat(jours[0]).replace(tzinfo=PARIS) - dt.timedelta(days=1)
        fin = dt.datetime.fromisoformat(jours[-1]).replace(tzinfo=PARIS) + dt.timedelta(days=1)
        if debut <= instant < fin:
            return tour
    return None


def rappels(etat, maintenant):
    envoyes = lire(ENVOYES, [])
    for heure in CRENEAUX:
        h, m = map(int, heure.split(":"))
        slot = maintenant.replace(hour=h, minute=m, second=0, microsecond=0)
        cle = f"creneau {slot:%Y-%m-%d} {heure}"
        if cle in envoyes or not (slot - AVANCE <= maintenant < slot + RETARD):
            continue
        attente = file_attente(etat)
        if attente and not silence(slot):
            v = attente[0]
            # raises on network error: retried next minute, inside the window
            notifier(f"📲 À poster à {heure} : {v['id']} {v['figure']} ({v['style']})\n"
                     f"{len(attente)} en attente. [Ouvrir la page]({PAGE})")
        ecrire(ENVOYES, [c for c in envoyes if c.startswith("creneau ")][-40:] + [cle])


def menage(etat, maintenant):
    jour = maintenant.strftime("%Y-%m-%d")
    for e in etat.values():
        if e.get("statut") in FINIS and e.get("fichier"):
            src = VIDEOS / Path(e["fichier"]).name
            if src.is_file():
                dest = CORBEILLE / jour
                dest.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), dest / src.name)
                print(f"corbeille : {src.name} ({e['statut']})", flush=True)
    limite = (maintenant - dt.timedelta(days=GARDE_CORBEILLE)).strftime("%Y-%m-%d")
    for d in CORBEILLE.glob("*"):
        if d.is_dir() and d.name < limite:
            shutil.rmtree(d)
            print(f"corbeille vidée : {d.name}", flush=True)


def tour():
    etat = lire(DATA / "etat.json", None)
    if etat is None:
        return
    maintenant = dt.datetime.now(PARIS)
    rappels(etat, maintenant)
    menage(etat, maintenant)


if __name__ == "__main__":
    os.umask(0o002)     # the state stays writable by the labo's group (etat.py there)
    VIDEOS.mkdir(parents=True, exist_ok=True)
    CORBEILLE.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=ThreadingHTTPServer((ADRESSE, PORT), Api).serve_forever, daemon=True).start()
    print(f"highkey-service sur {ADRESSE}:{PORT}", flush=True)
    while True:
        try:
            tour()
        except Exception as err:   # keep running; next minute retries
            print(f"erreur : {err}", file=sys.stderr, flush=True)
        time.sleep(60)
