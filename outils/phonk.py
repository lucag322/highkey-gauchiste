#!/usr/bin/env python3
"""Générateur du style phonk infographie : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (I1-I3, réf @nvidia.rtx.2060 ; modèle lot9 I3 Guetté) : la figure énonce une mesure ou un chiffre, en plans
synchro avec sous-titres DIN Condensed blancs mot à mot (chaque mot entre en 4 images quand il est dit, mots-clés en rouge #E4002B),
entrecoupés d'inserts « hologramme » (objets filaires teal en 3D, chiffre rouge, étiquettes sur les mots : hologramme.py) qui
portent le reste de la phrase ; musique phonk baissée sous la voix, qui monte avant la fin de la phrase ; au drop (entrée du 808),
B-roll du meeting toutes les deux frappes, décalage RVB 2 images sur chaque coupe, une étiquette de lieu, un dernier insert ;
couleurs naturelles avec un peu de punch ; carton final hologramme sur le dernier plan. 20 s max, 12-14 coupes / 10 s après le drop.
Chiffres : seulement ceux que la figure dit dans la phrase.

Usage : python phonk.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=V1,HUD1]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  mots écrits comme à l'écran (majuscules, apostrophe droite, sans ponctuation) ; rouge [i…] : mots-clés en rouge ;
  son.montee : temps timeline où la musique commence à remonter sous la voix (défaut : 0,4 s avant la fin de la phrase) ;
  sources {CLE: {…, zone}} : coordonnées en 1920×1080, sans logo de chaîne ni pupitre écrit ;
  plans, chacun : id, type (plan | holo), fin, pourquoi ;
    textes [{mots: [i0, i1]}] : les mots dits pendant le plan ; sur un plan, sous-titres (un bloc à la fois, de son premier mot au
      bloc suivant ou à la fin du plan) ; sur un holo, portés par l'insert (pas de sous-titres) ;
    plan : src, t (« synchro » ou temps source), visage [x,y] ou fixe [x,y] ou auto, vh, zoom [début, fin] (défaut [1, 1.04]), zone,
      etiquette {titre, sous, y (haut du cadre, fraction de la hauteur), point [x,y] (px sortie, facultatif)},
      lignes [nom, suite] sur le dernier plan : carton final (suite en chiffres : « 2027 » en rouge ; sinon parti ou ville en petit) ;
    holo : scene (une de hologramme.SCENES) et ses paramètres (voir chaque scène) ; « …_mot » : indice du mot qui déclenche
      l'élément (étiquette, chiffre…).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import socle
from socle import Edit, Erreur, W, H, FPS, fr, write_mov, crop_916
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from fx import gblur, grain, vignette, ease_out, rgb_split
import hologramme

F_CAP = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
ROUGE, BLANC = (228, 0, 43), (250, 250, 250)
Y_CAP, EM_CAP, L_CAP = 0.635, 175, 0.62          # sous-titres : centre à 0,635 H, 175 px max, bloc <= 62 % de la largeur
_fc = {}
def police(px):
    px = int(round(px))
    if px not in _fc: _fc[px] = ImageFont.truetype(F_CAP, px)
    return _fc[px]


# ---------------- image ----------------
VIG = vignette(np.ones((H, W, 3), np.float32), strength=0.30, power=2.4)
def couleur(img):
    """Couleurs naturelles, un peu de punch (courbe en S légère, saturation +6 %, netteté), vignette, grain."""
    s = img * img * (3 - 2 * img); img = img * 0.68 + s * 0.32
    g = img.mean(axis=2, keepdims=True); img = g + (img - g) * 1.06
    img = img + 0.35 * (img - gblur(img, 1.6))
    return grain(np.clip(img, 0, 1) * VIG, 0.012)


# ---------------- l'edit ----------------
class Phonk(Edit):
    STYLE = "Phonk infographie"
    MAX_S = 20.0
    SOUS_VOIX_DB = -13
    DEBUT_DB = -40
    PASSE_BAS = False
    FONDU_S = 0.35

    def courbe_musique(self, t, vfin, fin):
        """-13 dB sous la voix, remonte à -8 dB de son.montee à la fin de la phrase, pleine au drop."""
        r0 = self.e["son"].get("montee", vfin - 0.4)
        return np.interp(t, [0, 0.25, r0, vfin, self.DROP, fin], [self.DEBUT_DB, self.SOUS_VOIX_DB, self.SOUS_VOIX_DB, -8, 0, 0])

    def verifier_style(self):
        for pl in self.e["plans"]:
            if pl["type"] not in ("plan", "holo"): raise Erreur(f"{pl['id']} : type {pl['type']} (plan ou holo)")
            if pl["type"] == "plan" and not (pl.get("visage") or pl.get("fixe") or pl.get("auto")): raise Erreur(f"{pl['id']} : visage, fixe ou auto")
            if pl["type"] == "holo" and pl.get("scene") not in hologramme.SCENES:
                raise Erreur(f"{pl['id']} : scene {pl.get('scene')} ({', '.join(hologramme.SCENES)})")
        if len(self.e["plans"][-1].get("lignes", [])) not in (0, 2): raise Erreur("carton final : lignes [nom, suite]")

    def blocs(self, pl):
        """Sous-titres du plan : (indices des mots, temps de début, temps de fin)."""
        bs = [list(range(*b["mots"])) for b in pl.get("textes", [])]; fin = pl["bb"] / FPS
        return [(b, self.mots[b[0]][1], self.mots[s[0]][1] if s else fin) for b, s in zip(bs, bs[1:] + [None])]

    def sous_titres(self, img, t, t0, blocs):
        """Le bloc en cours, posé d'avance ; chaque mot entre en 4 images quand il est dit (de 118 % à 100 %, sans rebond)."""
        act = [b for b in blocs if b[1] <= t + 1e-3 < b[2]]
        if not act: return img
        idx = act[-1][0]; rouge = set(self.e.get("rouge", [])); em = EM_CAP
        while True:
            f = police(em); sp = f.getlength(" "); tot = sum(f.getlength(self.mots[i][0]) for i in idx) + sp * (len(idx) - 1)
            if tot <= L_CAP * W: break
            em -= 5
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dr = ImageDraw.Draw(lay); sh = Image.new("L", (W, H), 0); ds = ImageDraw.Draw(sh)
        x = W / 2 - tot / 2; y = Y_CAP * H
        for i in idx:
            mot, tm = self.mots[i]; ww = f.getlength(mot)
            if tm <= t + 1e-3:
                k = (t - max(tm, t0)) * FPS; fs = police(em * (1 + 0.18 * (1 - ease_out(k / 4))))
                dr.text((x + ww / 2, y), mot, font=fs, fill=(ROUGE if i in rouge else BLANC) + (255,), anchor="mm", stroke_width=9, stroke_fill=(0, 0, 0, 255))
                ds.text((x + ww / 2 + 5, y + 8), mot, font=fs, fill=190, anchor="mm", stroke_width=14)
            x += ww + sp
        m = np.asarray(sh.filter(ImageFilter.GaussianBlur(10)), np.float32)[..., None] / 255
        a = np.asarray(lay, np.float32) / 255
        return img * (1 - 0.6 * m) * (1 - a[..., 3:4]) + a[..., [2, 1, 0]] * a[..., 3:4]

    def holo(self, pl):
        sc = hologramme.SCENES[pl["scene"]]; p = {}
        for k, v in pl.items():
            if k.endswith("_mot"): p[k[:-4] + "_f"] = max(0, fr(self.mots[v][1]) - pl["a"])
            else: p[k] = v
        frames = [sc(i, pl["n"], p) for i in range(pl["n"])]
        for i, g in ((0, 8), (1, 4)):
            if i < len(frames): frames[i] = rgb_split(frames[i], g)
        return frames

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]
        if pl["type"] == "holo":
            frames = self.holo(pl); info = f"hologramme {pl['scene']}"
        else:
            pl.setdefault("zoom", [1.0, 1.04]); raw, views = self.cadrer(pl, haut=0.17); blocs = self.blocs(pl); frames = []
            et = pl.get("etiquette"); lignes = pl.get("lignes") if dernier else None
            for i in range(n):
                img = couleur(crop_916(raw[i], *views[i]))
                if a >= self.DROPF and i < 2 and not lignes: img = rgb_split(img, 7 if i == 0 else 3)   # impact sur la frappe, sans flash
                if a < self.DROPF: img = self.sous_titres(img, (a + i) / FPS, a / FPS, blocs)
                if et: img = hologramme.etiquette(img, i, et["titre"], et["sous"], int(et["y"] * H), et.get("point"))
                if lignes: img = hologramme.carton(img, i, lignes)
                frames.append(img)
            info = f"vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}"
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:5} {n:3} im  {info}")


if __name__ == "__main__":
    socle.lancer(Phonk, sys.argv[1:], __doc__)
