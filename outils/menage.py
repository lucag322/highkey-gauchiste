#!/usr/bin/env python3
"""Supprime du Mac les fichiers des edits finis : rien de highkey ne reste sur le Mac une fois publié.

Le dossier de travail ~/Movies/highkey-gauchiste est local (hors iCloud) et ne garde que les lots en cours ;
les HD vont sur hemma (highkey-sync), qui les supprime 7 jours après publication (choix de Luca, 19/12/2026).

Usage : menage.py [--go]   supprime les lots dont tous les edits sont finis (programmee, publiee,
                           brouillon, retiree), et dans les autres lots les gen/<id> et HD des edits finis ;
                           sans --go : affiche seulement
"""
import json, shutil, sys
from collections import defaultdict
from pathlib import Path

RACINE = Path.home() / "Movies/highkey-gauchiste"
FINIS = {"programmee", "publiee", "brouillon", "retiree"}


def disque(p):
    return sum(f.stat().st_blocks * 512 for f in p.rglob("*") if f.is_file()) if p.is_dir() else p.stat().st_blocks * 512


def libre():
    return shutil.disk_usage(Path.home()).free


def menage(go):
    etat = json.loads((RACINE / "_claude/etat.json").read_text())
    par_lot = defaultdict(list)
    for id, e in etat.items():
        if e.get("lot"):
            par_lot[e["lot"]].append((id, e))
    cibles = []
    for lot, edits in sorted(par_lot.items()):
        if not (RACINE / lot).is_dir():
            continue
        if all(e.get("statut") in FINIS for _, e in edits):
            cibles.append(RACINE / lot)
            continue
        for id, e in edits:
            if e.get("statut") in FINIS:
                cibles += [p for p in (RACINE / lot / "_claude/gen" / id, RACINE / (e.get("fichier") or "-")) if p.exists()]
    total = sum(disque(c) for c in cibles)
    print(f"{len(cibles)} éléments, {total / 1e9:.1f} Go ; libre : {libre() / 1e9:.1f} Go")
    if not go:
        for c in cibles:
            print("  ", c.relative_to(RACINE))
        return
    for c in cibles:
        shutil.rmtree(c) if c.is_dir() else c.unlink()
    print(f"supprimé ; libre : {libre() / 1e9:.1f} Go")


if __name__ == "__main__":
    menage("--go" in sys.argv[1:])
