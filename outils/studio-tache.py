#!/usr/bin/env python3
"""Écrit la consigne Codex pour programmer des vidéos dans TikTok Studio, depuis _claude/etat.json.

Usage : studio-tache.py 2026-11-01 [2026-11-02 ...]   (vidéos en statut hd datées de ces jours)
        studio-tache.py --noms melenchon-R8,panot-A1   (vidéos précises, statut hd)
Écrit aussi a-publier/legendes-txt/<nom>.txt (légende + hashtags) pour le copier-coller.
Après le rapport de Codex : etat.py maj <id> statut=programmee pour chaque vidéo programmée.
Puis : codex-gui --apps "Google Chrome,TextEdit" --autorise "Programmer" "$(studio-tache.py ...)"
"""
import sys
from pathlib import Path

import etat

STUDIO = etat.RACINE / "_claude/studio"
PUB = etat.RACINE / "a-publier"

args = sys.argv[1:]
if not args:
    sys.exit(__doc__)
edits = [e for e in etat.lire().values() if e.get("statut") == "hd"]
if args[0] == "--noms":
    videos = [e for n in args[1].split(",") for e in edits if Path(e.get("fichier", "")).stem == n]
else:
    videos = sorted((e for e in edits if e.get("date") in args), key=lambda e: (e["date"], e["heure"]))
manquants = [e.get("fichier", "?") for e in videos if not (etat.RACINE / e.get("fichier", "-")).exists()]
if manquants:
    print("Fichiers absents, ignorés :", ", ".join(manquants), file=sys.stderr)
videos = [e for e in videos if e.get("fichier") not in manquants]
if not videos:
    sys.exit("Aucune vidéo à programmer pour ces critères.")

memo = (STUDIO / "memo-codex.md").read_text()
lignes = [
    f"Dans Google Chrome, la fenêtre au premier plan montre TikTok Studio (compte @highkey.gauchiste). "
    f"Programme ces {len(videos)} vidéos une par une, dans cet ordre, depuis https://www.tiktok.com/tiktokstudio/upload. "
    "Ne clique jamais Supprimer, Publier, Publier maintenant ni Leave.",
    "",
    "Avant de commencer, ouvre https://www.tiktok.com/tiktokstudio/content et relève les publications programmées : "
    "ne programme jamais une vidéo qui y figure déjà (même début de légende et même horaire). "
    "Des onglets Chrome peuvent contenir des formulaires déjà remplis par un appel précédent : reprends-les au lieu de refaire l'import.",
    "",
    "Suis ce mémo, écrit à partir des appels précédents :",
    "",
    memo,
    "",
]
(PUB / "legendes-txt").mkdir(exist_ok=True)
for i, e in enumerate(videos, 1):
    nom = Path(e["fichier"]).stem
    (PUB / "legendes-txt" / f"{nom}.txt").write_text(f"{e['legende']}\n\n{e['hashtags']}")
    j, m, a = e["date"].split("-")[2], e["date"].split("-")[1], e["date"].split("-")[0]
    lignes.append(
        f"Vidéo {i} : vidéo {etat.RACINE / e['fichier']} ; texte {PUB}/legendes-txt/{nom}.txt ; "
        f"programmer le {j}/{m}/{a} à {e['heure']}."
    )
lignes += [
    "",
    "À la fin, rends un tableau de toutes les vidéos programmées (y compris celles d'avant) : "
    "fichier ou début de légende, date et heure affichées, description affichée ; "
    "la raison pour toute vidéo de cette liste non programmée ; puis la section « Leçons ».",
]
print("\n".join(lignes))
