#!/usr/bin/env python3
"""Générateur du style archivage lazy : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (Z1-Z4, recette prepa85 ; modèle lot9 Z4 Mélenchon) : la figure à travers les années. Plan synchro où elle
dit sa phrase avec des sous-titres blancs natifs (Inter, contour fin, ombre douce, sans animation), bloom léger qui monte vers
le drop pendant que la musique étouffée remonte ; au drop, les archives dans l'ordre des années, une par frappe réelle, couleurs
d'origine (archives 4:3 bordées puis recadrées), poussée avant qui accélère jusqu'à la coupe, bloom fort au drop qui retombe et
repulse sur chaque coupe ; carton final sur la dernière image assombrie (Mélenchon : JEAN-LUC MÉLENCHON puis 2027 en rouge sur
une frappe), fondu au noir. 20 s max.

Usage : python archivage.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=P0,B3]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> (ralentis déjà interpolés) puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  mots écrits comme dans les sous-titres (casse et ponctuation normales) ;
  textes [{mots: [i0, i1], lignes [nb de mots par ligne…]}] au niveau de l'edit : sous-titres, un bloc à la fois, de son
    premier mot au bloc suivant ou au drop ;
  sources {CLE: {…, legende (origine et date de l'archive), zone}} : coordonnées en 1920×1080, archive 4:3 bordée de noir
    (image utile x 240-1680) ;
  plans, chacun : id, type (plan), fin, pourquoi, src, t, visage [x,y] ou fixe [x,y], vh, zone, haut (défaut 0.17),
    pousse_de (amplitude de la poussée avant, défaut 0.05 sous 40 images, 0.08 au-delà), ralenti ;
  glow "#RRGGBB" (facultatif) : glow léger de cette couleur sur les plans après le drop (Z4 refait : rose #FF8CC8) ;
    lignes [texte, …] et lignes_t [temps timeline de chaque ligne] sur le dernier plan : carton final (dernière ligne rouge).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import socle
from socle import Edit, Erreur, W, H, FPS, write_mov, crop_916, hexc
import numpy as np, cv2
from contextes import calque_sous, poser_sous

ROUGE = (0xC4, 0x17, 0x17)                       # rouge de la fiche prepa85
SOUS = dict(px=64, poids=600, y0=int(H * 0.58), lh=84)
CARTE_Y = int(H * 0.55)


def bloom(img, k):
    """Bloom couleur des zones claires (trois flous), en écran."""
    if k <= 0.01: return img
    sm = cv2.resize(img, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    hi = sm * np.clip((sm.max(2, keepdims=True) - 0.58) / 0.32, 0, 1)
    g = cv2.GaussianBlur(hi, (0, 0), 5) * 0.55 + cv2.GaussianBlur(hi, (0, 0), 16) * 0.75 + cv2.GaussianBlur(hi, (0, 0), 40) * 0.45
    return 1 - (1 - img) * (1 - np.clip(cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR) * k, 0, 1))


def glow_teinte(img, c, k=0.45):
    """Glow léger teinté (BGR c) des zones claires, en écran, plus une touche de la teinte dans les noirs."""
    sm = cv2.resize(img, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    hi = np.clip((sm.mean(2) - 0.30) / 0.55, 0, 1)
    g = cv2.GaussianBlur(hi, (0, 0), 10) * 0.6 + cv2.GaussianBlur(hi, (0, 0), 30) * 0.6
    g = cv2.resize(g, (W, H), interpolation=cv2.INTER_LINEAR)[..., None] * c * k
    return 1 - (1 - (img + (1 - img) * c * 0.04)) * (1 - np.clip(g, 0, 1))


class Archivage(Edit):
    STYLE = "Archivage lazy"
    MAX_S = 20.0
    SOUS_VOIX_DB = -12
    DEBUT_DB = -12
    PASSE_BAS_HZ = 500
    FONDU_S = 1.0

    def preparer(self):
        self.sous = []
        for b in self.e.get("textes", []):
            i0, i1 = b["mots"]; mots = [m for m, _ in self.mots[i0:i1]]; lignes, k = [], 0
            for nb in b.get("lignes", [i1 - i0]): lignes.append(" ".join(mots[k:k + nb])); k += nb
            self.sous.append(dict(lignes=tuple(lignes), t0=self.mots[i0][1]))
        for c, d in zip(self.sous, self.sous[1:] + [None]): c["t1"] = d["t0"] if d else self.DROP
        self.coupes = [pl["a"] / FPS for pl in self.e["plans"] if pl["a"] > self.DROPF]

    def verifier_style(self):
        self.preparer(); plans = self.e["plans"]
        for pl in plans:
            if pl["type"] != "plan": raise Erreur(f"{pl['id']} : type plan seulement")
            if not (pl.get("visage") or pl.get("fixe")): raise Erreur(f"{pl['id']} : visage ou fixe")
        der = plans[-1]
        if der.get("lignes") and len(der.get("lignes_t", der["lignes"])) != len(der["lignes"]): raise Erreur("lignes_t : un temps par ligne")

    def eclat(self, t):
        """Force du bloom : léger, monte vers le drop ; fort au drop puis retombe ; repulse sur chaque coupe."""
        rise0 = max(0.0, self.DROP - 2.4)
        if t < self.DROP: return 0.08 + 0.30 * np.clip((t - rise0) / (self.DROP - rise0), 0, 1) ** 2
        return 0.30 + 0.80 * np.exp(-(t - self.DROP) / 0.50) + sum(0.25 * np.exp(-(t - c) / 0.20) for c in self.coupes if t >= c)

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]; frames = []
        pl.setdefault("zoom", [1.0, 1.0 + pl.get("pousse_de", 0.05 if n < 40 else 0.08)]); pl.setdefault("pousse", "in")
        raw, views = self.cadrer(pl, haut=0.17)
        lignes = pl.get("lignes") if dernier else None
        if lignes:
            lt = pl.get("lignes_t") or [a / FPS + k * 0.45 for k in range(len(lignes))]
            cal = [calque_sous((l,), px=150 if k == len(lignes) - 1 and k else 70, poids=800 if k == len(lignes) - 1 and k else 700,
                               y0=CARTE_Y + (104 if k else 0), lh=0, couleur=ROUGE if k == len(lignes) - 1 and k else (255, 255, 255))
                   for k, l in enumerate(lignes)]
        for i in range(n):
            t = (a + i) / FPS
            img = bloom(crop_916(raw[i], *views[i]), self.eclat(t))
            if self.e.get("glow") and a >= self.DROPF: img = glow_teinte(img, hexc(self.e["glow"]))
            sous = [c for c in self.sous if c["t0"] - 1e-3 <= t < c["t1"]] if a < self.DROPF else []
            if sous: img = poser_sous(img, calque_sous(sous[0]["lignes"], **SOUS))
            if lignes:
                img = img * (1 - 0.40 * np.clip((t - lt[0]) / 0.12, 0, 1))          # l'image s'assombrit sous le carton
                for k, (c, tk) in enumerate(zip(cal, lt)):
                    if t >= tk - 1e-3: img = poser_sous(img, c, np.clip((t - tk) / (0.12 if k == 0 else 0.06), 0, 1))
            if dernier and i >= n - 21: img = img * (n - i) / 21                       # fondu au noir 0,7 s
            frames.append(img)
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:5} {n:3} im  vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}")


if __name__ == "__main__":
    socle.lancer(Archivage, sys.argv[1:], __doc__)
