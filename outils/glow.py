#!/usr/bin/env python3
"""Générateur du style glow : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (G1-G5 ; modèle lot3 G4 Obono) : une réplique de la figure (débat TV, interview), cartons de mots
Avenir Next Bold Italic tout en blanc, halo de couleur prise dans la vidéo et contour sombre, chaque mot qui apparaît sec
quand il est dit (jamais de rouge, jamais de guillemets) ; image toujours en couleur (jamais de N&B, Luca 26/10) : contraste
doux, couleurs un peu plus riches, bloom teinté, vignette légère, grain fin ; musique étouffée sous la voix, flash teinté au
drop puis rafale de gros plans coupés sur les kicks (poussée lente qui s'arrête sur le kick suivant, quelques ralentis),
dernier plan en fondu au noir. 15 s max. Mélenchon : carton final « JEAN-LUC MÉLENCHON » / « 2027 ».

Usage : python glow.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=A1,B3]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> (ralentis déjà interpolés) puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  mots écrits comme à l'écran (majuscules, sans ponctuation) ;
  halo "#RRGGBB" (couleur prise dans la vidéo : mur, décor, lumière) ; bloom "#RRGGBB" (teinte du bloom, défaut #FFCDEB) ;
  textes [{mots: [i0, i1]}] au niveau de l'edit : un carton, posé en 1 à 3 lignes au centre (y 60 %), visible de son
    premier mot au carton suivant ou au drop, quel que soit le plan ;
  sources {CLE: {…, zone [x0,y0,x1,y1]}} : partie utilisable de l'image 1920×1080, sans logo ni bandeau ;
  plans, chacun : id, type (plan | carton), fin, pourquoi ;
    plan : src, t (« synchro » ou temps source ; une autre prise où elle dit les mêmes mots marche si les lèvres raccordent),
      visage [x,y] ou fixe [x,y], vh, zoom [début, fin] (défaut [1, 1.02]), dx, haut (défaut 0.16), ralenti (30-99 %),
      zone, flash (intensité d'un flash doux à l'entrée, ex. 0.35 sur une coupe dans la même caméra ; le plan du drop a
      d'office un flash teinté de 0,75), reflet (px : la source est prolongée sous la zone par le reflet flouté des lignes
      du dessus, pour un gros plan coincé par un bandeau) ;
    carton : lignes [texte, …] sur noir, en blanc avec le halo.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import itertools
import socle
from socle import Edit, Erreur, W, H, FPS, hexc, write_mov, crop_916
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fx import vignette, grain, gblur, ease_out

F_TEXTE = ("/System/Library/Fonts/Avenir Next.ttc", 1)       # Avenir Next Bold Italic
TEXTE_Y, LARGEUR, EM_MAX, EM_MIN, INTERLIGNE = 0.60, 0.60, 110, 100, 1.15   # zone sûre TikTok : bloc <= 60 % de large
FONDU = 18                                                   # images de fondu au noir à la fin (0,6 s)


# ---------------- texte ----------------
_fc = {}
def police(px):
    px = int(round(px))
    if px not in _fc: _fc[px] = ImageFont.truetype(F_TEXTE[0], px, index=F_TEXTE[1])
    return _fc[px]

def disposer(mots):
    """Moins de lignes possible (1 à 3, équilibrées) avec un corps >= EM_MIN dans 60 % de la largeur ; sinon le plus gros corps.
    Renvoie (corps, [[indices des mots de chaque ligne]])."""
    f = police(100); sp = f.getlength(" ") / 100
    larg = lambda l: sum(f.getlength(mots[i]) / 100 for i in l) + sp * (len(l) - 1)
    best = None
    for n in range(1, min(3, len(mots)) + 1):
        for cut in itertools.combinations(range(1, len(mots)), n - 1):
            b = (0,) + cut + (len(mots),); ls = [list(range(b[k], b[k + 1])) for k in range(n)]
            mw = max(larg(l) for l in ls); em = min(EM_MAX, LARGEUR * W / mw)
            if best is None or (round(em, 1), -mw) > (round(best[0], 1), -best[2]): best = (em, ls, mw)   # égalité : lignes équilibrées
        if best[0] >= EM_MIN: break
    return best[0], best[1]

def neon(img, cartons, t, halo):
    """Mots blancs (apparition sèche au mot), halo de couleur large + serré, contour sombre."""
    act = [c for c in cartons if c["t0"] - 1e-3 <= t < c["t1"]]
    if not act: return img
    calque = Image.new("L", (W, H), 0); d = ImageDraw.Draw(calque)
    for c in act:
        f = police(c["em"]); sp = f.getlength(" "); lh = c["em"] * INTERLIGNE
        for li, l in enumerate(c["lignes"]):
            x = W / 2 - (sum(f.getlength(c["mots"][i][0]) for i in l) + sp * (len(l) - 1)) / 2
            y = TEXTE_Y * H + (li - (len(c["lignes"]) - 1) / 2) * lh
            for i in l:
                m, tm = c["mots"][i]
                if tm <= t + 1e-3: d.text((x, y), m, font=f, anchor="lm", fill=255)
                x += f.getlength(m) + sp
    a = np.asarray(calque, np.float32) / 255
    out = img
    for g in (np.clip(gblur(a, 9.6) * 2.2, 0, 1), np.clip(gblur(a, 3.2) * 1.6, 0, 1)): out = out * (1 - g[..., None]) + halo * g[..., None]
    sh = gblur(a, 2.2)
    for _ in range(3): out = out * (1 - sh[..., None])
    return out * (1 - a[..., None]) + a[..., None]


# ---------------- image ----------------
VIG = vignette(np.ones((H, W, 3), np.float32), strength=0.40, power=2.2)
def couleur(img, bloom):
    """Glow couleur : contraste doux, couleurs un peu plus riches, bloom teinté sur les hautes lumières, vignette, grain fin."""
    x = np.clip((img - 0.02) * 1.06, 0, 1); x = x * x * (3 - 2 * x) * 0.30 + x * 0.70
    lum = x @ np.array([0.114, 0.587, 0.299], np.float32)
    x = lum[..., None] + (x - lum[..., None]) * 1.08
    x = x + gblur(np.clip((x - 0.55) / 0.45, 0, 1), 18) * 0.50 * bloom
    return grain(np.clip(x, 0, 1) * VIG, 0.012, 1.4)


# ---------------- l'edit ----------------
class Glow(Edit):
    STYLE = "Glow"
    MAX_S = 15.0
    SOUS_VOIX_DB = -7
    DEBUT_DB = -7
    PASSE_BAS_HZ = 420
    FONDU_S = 1.2

    def __init__(self, chemin):
        super().__init__(chemin)
        self.halo = hexc(self.e["halo"]); self.bloom = hexc(self.e.get("bloom", "#FFCDEB"))
        mots = [m for m, _ in self.mots]; self.cartons = []
        for b in self.e.get("textes", []):
            i0, i1 = b["mots"]; em, lignes = disposer(mots[i0:i1])
            self.cartons.append(dict(mots=self.mots[i0:i1], em=em, lignes=lignes, t0=self.mots[i0][1]))
        for c, d in zip(self.cartons, self.cartons[1:] + [None]): c["t1"] = d["t0"] if d else self.DROP

    def verifier_style(self):
        if not self.e.get("halo"): raise Erreur("halo : couleur prise dans la vidéo (#RRGGBB)")
        for pl in self.e["plans"]:
            if pl["type"] not in ("plan", "carton"): raise Erreur(f"{pl['id']} : type {pl['type']} (plan ou carton)")
            if pl.get("textes"): raise Erreur(f"{pl['id']} : glow : textes au niveau de l'edit, pas du plan")
            if pl["type"] == "plan":
                if not (pl.get("visage") or pl.get("fixe")): raise Erreur(f"{pl['id']} : visage ou fixe")
                if not 30 <= pl.get("ralenti", 100) <= 100: raise Erreur(f"{pl['id']} : ralenti entre 30 et 100 %")

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]; frames = []; info = pl["type"]
        if pl["type"] == "carton":                                       # une ligne toutes les 0,45 s
            mots = [(l, a / FPS + k * 0.45) for k, l in enumerate(pl["lignes"])]
            em, _ = disposer(pl["lignes"]); cartons = [dict(mots=mots, em=em, lignes=[[k] for k in range(len(mots))], t0=0, t1=1e9)]
        else:
            cartons = self.cartons
            if pl.get("reflet"):                                          # zone prolongée vers le bas par reflet flouté
                s = self.sources(pl["src"]); z = list(pl.get("zone") or s.get("zone", [0, 0, 1920, 1080])); y1, r = z[3], pl["reflet"]
                pl["zone"] = z[:3] + [y1 + r]
            raw, views = self.cadrer(pl, haut=0.16)
            if pl.get("reflet"):
                for img in raw: img[y1:y1 + r] = gblur(np.ascontiguousarray(img[y1 - 1:y1 - r - 1:-1]), 2.0)
            z0, z1 = pl.get("zoom", [1.0, 1.02])
            info = f"vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}" + (f", ralenti {pl['ralenti']} %" if pl.get("ralenti") else "")
        apres = a >= self.DROPF
        for i in range(n):
            t = (a + i) / FPS
            if pl["type"] == "plan":
                cx, cy, vh = views[i]
                if apres:                                                # poussée qui ralentit et s'arrête sur le kick suivant
                    u = i / max(n - 1, 1); k = (z0 + (z1 - z0) * ease_out(u)) / (z0 + (z1 - z0) * u); vh = vh / k
                img = couleur(crop_916(raw[i], cx, cy, vh), self.bloom)
            else:
                img = np.zeros((H, W, 3), np.float32) + 0.012
            img = neon(img, cartons, t, self.halo)
            if a == self.DROPF:                                          # flash teinté sur le drop (4 images)
                fl = max(0.0, 0.75 * (1 - i / FPS / 0.13)); img = img + (1 - img) * fl * np.array([1.0, 0.92, 0.97], np.float32)
            elif pl.get("flash"):
                fl = max(0.0, pl["flash"] * (1 - i / FPS / 0.10)); img = img + (1 - img) * fl
            if dernier and i >= n - FONDU: img = img * (n - i) / FONDU
            frames.append(img)
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:5} {n:3} im  {info}")


if __name__ == "__main__":
    socle.lancer(Glow, sys.argv[1:], __doc__)
