#!/usr/bin/env python3
"""Générateur du style citation ciné : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (C2-C7 ; modèle lot4 C6 Rima Hassan) : la phrase de la figure en cartons, mot à mot quand il est
prononcé, serif Baskerville SemiBold en majuscules très espacées, mot-clé rouge en Caslon Graphique, jamais de guillemets ;
cartons sur noir en alternance avec les plans synchro de la figure (sépia lavé, vignette, grain), musique filtrée qui
monte sous la phrase ; au drop, B-roll en ralenti (salle, poing levé, regard), dernier plan en fondu au noir. 20 s max.
Mélenchon : carton final « JEAN-LUC MÉLENCHON » / « 2027 ».

Usage : python citation.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=Q1,B02]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> (ralentis déjà interpolés) puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  mots écrits comme à l'écran (majuscules, apostrophe ’, sans ponctuation) ; rouge [i…] : indices des mots en rouge ;
  sources {CLE: {…, zone [x0,y0,x1,y1]}} : partie utilisable de l'image 1920×1080, sans logo ni bandeau ;
  plans, chacun : id, type (noir | plan | carton), fin, pourquoi ;
    noir : fond noir et grain, pour les cartons de texte ;
    plan : src, t (« synchro » ou temps source), visage [x,y] ou fixe [x,y], vh, zoom [début, fin], dx, haut (défaut 0.17),
      ralenti (30-99 %), gain (exposition, défaut 1), zone (remplace celle de la source) ;
    textes (noir et plan) [{mots: [i0, i1], lignes [nb de mots par ligne…], em (taille, défaut 130), tr (approche en em,
      défaut 0.20 sur noir, 0.13 sur image ; réduire pour un mot long), y (centre, fraction de la hauteur, défaut 0.47 sur
      noir, 0.62 sur image)}] : un carton, visible de son premier mot au carton suivant ou à la fin du plan ;
    carton : lignes [texte, …] sur noir (dernière ligne rouge).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import os
import socle
from socle import Edit, Erreur, W, H, FPS, fr, write_mov, crop_916
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from fx import vignette, grain, gblur, ease_out

ROUGE, BLANC = (228, 0, 43), (242, 238, 232)
F_TEXTE = ("/System/Library/Fonts/Supplemental/Baskerville.ttc", 4)          # Baskerville SemiBold
F_ROUGE = os.path.expanduser("~/Library/Fonts/CaslonGraphique-Opti.otf")     # mot-clé : plus grand, approche serrée
ROUGE_ECH, ROUGE_TR = 1.22, 0.03
YMIN, YMAX = 0.12 * H, 0.75 * H                                              # zone sûre TikTok ; largeur <= 62 % (x 0,17-0,83)
FONDU = 18                                                                   # images de fondu au noir à la fin (0,6 s)


# ---------------- texte ----------------
_fc = {}
def police(rouge, px):
    px = int(round(px * (ROUGE_ECH if rouge else 1)))
    if (rouge, px) not in _fc:
        _fc[rouge, px] = ImageFont.truetype(F_ROUGE, px) if rouge else ImageFont.truetype(F_TEXTE[0], px, index=F_TEXTE[1])
    return _fc[rouge, px]

def approche(rouge, em, tr): return ROUGE_TR * em * ROUGE_ECH if rouge else tr * em
def largeur_mot(m, rouge, em, tr): return sum(police(rouge, em).getlength(c) for c in m) + approche(rouge, em, tr) * max(len(m) - 1, 0)
def espace(em, tr): return police(False, em).getlength(" ") + 2 * tr * em
def largeur_ligne(li, em, tr): return sum(largeur_mot(m, r, em, tr) for m, _, r in li) + espace(em, tr) * max(len(li) - 1, 0)

def taille(lignes, em, tr):
    """em réduit pour que la ligne la plus longue tienne dans 62 % de la largeur."""
    return min(em, min(0.62 * W / (largeur_ligne(li, 100, tr) / 100) for li in lignes))

def dessiner(img, lignes, y, em, tr, t, sur_image):
    """Lignes [(MOT, temps d'apparition, rouge)] centrées en y (fraction de H) ; chaque mot apparaît en 4 images, sans rebond.
    Sur une image, une ombre sombre floue derrière les lettres."""
    calque = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dr = ImageDraw.Draw(calque)
    ombre = Image.new("L", (W, H), 0); do = ImageDraw.Draw(ombre); lh = em * 1.32
    y0 = y * H - len(lignes) * lh / 2
    for k, li in enumerate(lignes):
        vis = [w for w in li if w[1] <= t + 1e-3]
        if not vis: continue
        x = W / 2 - largeur_ligne(vis, em, tr) / 2; yb = y0 + k * lh + em * 0.95
        for m, tm, rouge in vis:
            a = ease_out((t - tm) / 0.12); f = police(rouge, em); ap = approche(rouge, em, tr)
            for c in m:
                if sur_image: do.text((x, yb), c, font=f, anchor="ls", fill=int(235 * a), stroke_width=max(3, int(em * 0.06)), stroke_fill=int(235 * a))
                dr.text((x, yb), c, font=f, anchor="ls", fill=(ROUGE if rouge else BLANC) + (int(255 * a),))
                x += f.getlength(c) + ap
            x += espace(em, tr) - ap
    if sur_image:
        img = img * (1 - 0.85 * np.asarray(ombre.filter(ImageFilter.GaussianBlur(em * 0.10)), np.float32)[..., None] / 255)
    c = np.asarray(calque, np.float32) / 255
    return img * (1 - c[..., 3:4]) + c[..., [2, 1, 0]] * c[..., 3:4]


# ---------------- image ----------------
TEINTE = np.array([0.93, 1.0, 1.05], np.float32)
VIG = vignette(np.ones((H, W, 3), np.float32), strength=0.62, power=2.0)
def sepia(img):
    """Sépia lavé : presque N&B, contraste doux, noirs levés, léger flou, vignette, grain (C2-C7)."""
    y = img @ np.array([0.114, 0.587, 0.299], np.float32)
    x = np.clip(y[..., None] * 0.84 + img * 0.16, 0, 1); x = x * x * (3 - 2 * x) * 0.55 + x * 0.45
    x = gblur((0.055 + x * 0.83) * TEINTE, 0.8)
    return grain(x * VIG, 0.028, 1.6)

def noir(): return grain(np.zeros((H, W, 3), np.float32) + 0.012, 0.012, 1.6)


# ---------------- l'edit ----------------
class Citation(Edit):
    STYLE = "Citation ciné"
    MAX_S = 20.0
    SOUS_VOIX_DB = -7
    DEBUT_DB = -11
    PASSE_BAS_HZ = 1200
    FONDU_S = 0.6

    def cartons(self, pl):
        """Cartons du plan : lignes [(MOT, temps timeline, rouge)], y, em, tr, début et fin d'affichage."""
        rouge = set(self.e.get("rouge", [])); sur_image = pl["type"] == "plan"; out = []
        for b in pl.get("textes", []):
            i0, i1 = b["mots"]; mots = [(self.mots[i][0], self.mots[i][1], i in rouge) for i in range(i0, i1)]
            lignes, k = [], 0
            for nb in b.get("lignes", [i1 - i0]): lignes.append(mots[k:k + nb]); k += nb
            if k != i1 - i0: raise Erreur(f"{pl['id']} : « lignes » {b.get('lignes')} ne fait pas {i1 - i0} mots")
            tr = b.get("tr", 0.13 if sur_image else 0.20)
            out.append(dict(lignes=lignes, tr=tr, em=taille(lignes, b.get("em", 130), tr), y=b.get("y", 0.62 if sur_image else 0.47), t0=mots[0][1]))
        for c, d in zip(out, out[1:] + [None]): c["t1"] = d["t0"] if d else pl["bb"] / FPS
        return out

    def verifier_style(self):
        for pl in self.e["plans"]:
            if pl["type"] not in ("noir", "plan", "carton"): raise Erreur(f"{pl['id']} : type {pl['type']} (noir, plan ou carton)")
            if pl["type"] == "plan":
                if not (pl.get("visage") or pl.get("fixe")): raise Erreur(f"{pl['id']} : visage ou fixe")
                if not 30 <= pl.get("ralenti", 100) <= 100: raise Erreur(f"{pl['id']} : ralenti entre 30 et 100 %")
            for c in self.cartons(pl):
                h = len(c["lignes"]) * c["em"] * 1.32
                if c["y"] * H - h / 2 < YMIN or c["y"] * H + h / 2 > YMAX:
                    raise Erreur(f"{pl['id']} : carton hors de la zone sûre TikTok (y {YMIN:.0f}-{YMAX:.0f}) : baisser em ou déplacer y")

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]; frames = []; info = pl["type"]
        if pl["type"] == "carton":                                       # une ligne toutes les 0,45 s, la dernière en rouge
            lignes = [[(l, a / FPS + k * 0.45, k == len(pl["lignes"]) - 1 and len(pl["lignes"]) > 1)] for k, l in enumerate(pl["lignes"])]
            em = taille(lignes, 130, 0.20); cartons = [dict(lignes=lignes, tr=0.20, em=em, y=0.47, t0=0, t1=1e9)]
        else:
            cartons = self.cartons(pl)
        if pl["type"] == "plan":
            raw, views = self.cadrer(pl, haut=0.17)
            info = f"vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}" + (f", ralenti {pl['ralenti']} %" if pl.get("ralenti") else "")
        for i in range(n):
            t = (a + i) / FPS
            img = sepia(crop_916(raw[i] * pl.get("gain", 1.0), *views[i])) if pl["type"] == "plan" else noir()
            for c in cartons:
                if c["t0"] - 1e-3 <= t < c["t1"]: img = dessiner(img, c["lignes"], c["y"], c["em"], c["tr"], t, pl["type"] == "plan")
            if dernier and i >= n - FONDU: img = img * ((n - i) / FONDU) ** 1.5
            frames.append(img)
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:5} {n:3} im  {info}")


if __name__ == "__main__":
    socle.lancer(Citation, sys.argv[1:], __doc__)
