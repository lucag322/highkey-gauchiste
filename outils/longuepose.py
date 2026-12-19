#!/usr/bin/env python3
"""Générateur du style longue pose N&B : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (V1, V3-V5 ; modèle lot9 V5 Mélenchon, inspi nobleactually) : une longue pose SANS coupe en son direct,
gros plan de la figure qui dit sa phrase pendant que la musique monte dessous, cartons Arial Black blancs ligne par ligne
(chaque ligne entre quand son premier mot est dit, la ligne du mot-clé en rouge et plus grande, bas du bloc à y 1420) ; le drop
tombe sur la fin de la pose (la fin de la phrase peut passer sur le plan suivant), flash blanc court, puis accélération sur les
frappes réelles (plans de plus en plus courts : foule, figure de dos, de profil, doigt levé…) ; N&B très contrasté, grain ;
dernier plan avec fondu au noir. 15 s max. Mélenchon : JEAN-LUC / MÉLENCHON / 2027 sur le dernier plan.

Usage : python longuepose.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=pose,fin]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  mots écrits comme à l'écran (majuscules, sans ponctuation) ; rouge [i…] : mots-clés (leur ligne est rouge et plus grande) ;
  sources {CLE: {…, zone [x0,y0,x1,y1]}} : partie utilisable de l'image 1920×1080, sans logo ni pupitre écrit ;
  plans, chacun : id, type (plan), fin, pourquoi, src, t (« synchro » ou temps source), visage [x,y] ou fixe [x,y], vh,
    zoom [début, fin] (défaut [1, 1.03]), dx, haut (défaut 0.15), en_haut (true : cadre calé en haut de la zone, tout l'air
    au-dessus du crâne), ralenti, zone ;
    textes [{mots: [i0, i1], lignes [nb de mots par ligne…]}] : un carton, visible de son premier mot au carton suivant ou à
      la fin du plan ;
    lignes [texte, …] sur le dernier plan : carton de fin posé sur l'image (dernière ligne rouge).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools
import socle
from socle import Edit, Erreur, W, H, FPS, skey, write_mov, crop_916
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from fx import vignette, ease_out

ROUGE, BLANC = (0xE4, 0x00, 0x2B), (255, 255, 255)
F_BLACK = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
Y_BAS, L_TEXTE, L_GROS = 1420, 640, 700         # bas du bloc et largeurs max (zone sûre TikTok : x 0,17-0,83)
FONDU = 9                                       # images de fondu au noir à la fin (0,3 s)


# ---------------- image ----------------
def nb(bgr, rng):
    """N&B très contrasté (courbe en S forte), léger halo des hautes lumières, vignette, noirs #0A0A0A, blancs #E8E8E8, grain."""
    g = 0.12 * bgr[..., 0] + 0.48 * bgr[..., 1] + 0.40 * bgr[..., 2]
    g = np.power(np.clip((g - 0.03) / 0.80, 0, 1), 0.82)
    g = 0.35 * g + 0.65 * (g * g * (3 - 2 * g))
    small = cv2.resize(g, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    g = g + cv2.resize(cv2.GaussianBlur(np.clip(small - 0.6, 0, None) * 2.0, (0, 0), 8), (W, H)) * 0.30
    g = vignette(g[..., None], 0.42, 2.2)[..., 0]
    g = 0.039 + np.clip(g, 0, 1) * (0.91 - 0.039)
    g = g + cv2.resize(rng.normal(0, 1, (H // 2, W // 2)).astype(np.float32), (W, H)) * 0.03
    return np.repeat(np.clip(g, 0, 1)[..., None], 3, 2)


# ---------------- texte ----------------
@functools.lru_cache(None)
def police(size): return ImageFont.truetype(F_BLACK, max(8, int(size)))

def ajuste(txt, maxw, start):
    s = start
    while police(s).getlength(txt) > maxw: s -= 4
    return s

@functools.lru_cache(None)
def calque_ligne(txt, col, size, yc, echelle):
    """Une ligne Arial Black, contour noir, ombre floue large ; RGBA float."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay); ds = ImageDraw.Draw(sh)
    sz = max(8, int(size * echelle)); f = police(sz); sw = max(4, int(sz * 0.045))
    x0, y0, x1, y1 = d.textbbox((0, 0), txt, font=f, stroke_width=sw)
    x = W / 2 - (x1 - x0) / 2 - x0; y = yc - (y1 - y0) / 2 - y0
    ds.text((x, y + sz * 0.05), txt, font=f, fill=(0, 0, 0, 225), stroke_width=sw * 5, stroke_fill=(0, 0, 0, 225))
    d.text((x, y), txt, font=f, fill=col + (255,), stroke_width=sw, stroke_fill=(0, 0, 0, 255))
    return np.asarray(Image.alpha_composite(sh.filter(ImageFilter.GaussianBlur(22)), lay)).astype(np.float32) / 255

def empiler(lignes, gap=0.18):
    """[(t, texte, couleur, taille)] -> [(t, texte, couleur, taille, centre y)], bas du bloc à Y_BAS."""
    out = []; y = 0.0
    for i, (t, txt, col, size) in enumerate(lignes):
        if i: y += out[-1][3] * (0.5 + gap) + size * 0.5
        out.append((t, txt, col, size, y))
    dec = Y_BAS - (out[-1][4] + out[-1][3] * 0.5)
    return [(t, txt, col, size, y + dec) for t, txt, col, size, y in out]

def tailles(lignes):
    """Lignes [(texte, rouge)] -> tailles : les lignes blanches à la même taille, plus petites que le mot-clé rouge."""
    rouges = [ajuste(txt, L_GROS, 200) for txt, r in lignes if r]
    blanc = min([ajuste(txt, L_TEXTE, 130) for txt, r in lignes if not r] + ([int(min(rouges) * 0.85)] if rouges else []), default=130)
    return [ajuste(txt, L_GROS, 200) if r else blanc for txt, r in lignes]

def poser(img, lignes, t):
    """Chaque ligne entre à son temps (3 images, sans rebond : la rouge de 115 %, les blanches de 110 %)."""
    for t1, txt, col, size, y in lignes:
        if t < t1: continue
        e = ease_out(min((t - t1) * FPS / 3.0 + 1 / 3.0, 1.0)); rouge = col == ROUGE
        ech = round((1.15 - 0.15 * e) if rouge else (1.10 - 0.10 * e), 3)
        c = calque_ligne(txt, col, size, y, ech); a = c[..., 3:4] * min(1.0, 0.35 + e)
        img = img * (1 - a) + c[..., 2::-1] * a
    return img


# ---------------- l'edit ----------------
class LonguePose(Edit):
    STYLE = "Longue pose N&B"
    MAX_S = 15.0
    SOUS_VOIX_DB = -14
    DEBUT_DB = -22
    PASSE_BAS = False
    FONDU_S = 0.4
    VOIX_APRES_DROP = 0.8

    def cartons(self, pl):
        rouge = set(self.e.get("rouge", [])); out = []
        for b in pl.get("textes", []):
            i0, i1 = b["mots"]; lignes, k = [], i0
            for nbm in b.get("lignes", [i1 - i0]):
                lignes.append((" ".join(m for m, _ in self.mots[k:k + nbm]), any(j in rouge for j in range(k, k + nbm)), self.mots[k][1])); k += nbm
            ts = tailles([(txt, r) for txt, r, _ in lignes])
            out.append(dict(t0=self.mots[i0][1], lignes=empiler([(t, txt, ROUGE if r else BLANC, s) for (txt, r, t), s in zip(lignes, ts)])))
        for c, d in zip(out, out[1:] + [None]): c["t1"] = d["t0"] if d else pl["bb"] / FPS
        return out

    def fin(self, pl):
        """Carton de fin sur l'image : une ligne trop longue passe à un mot par ligne ; dernière ligne rouge."""
        a = pl["a"] / FPS; lignes = []
        for k, txt in enumerate(pl["lignes"]):
            rouge = k == len(pl["lignes"]) - 1 and len(pl["lignes"]) > 1
            lignes += [(m, rouge) for m in (txt.split() if not rouge and ajuste(txt, L_TEXTE, 150) < 120 else [txt])]
        blanc = min(ajuste(txt, L_TEXTE, 150) for txt, r in lignes if not r) if any(not r for _, r in lignes) else 150
        return empiler([(a, txt, ROUGE if r else BLANC, ajuste(txt, 420, 260) if r else blanc) for txt, r in lignes])

    def verifier_style(self):
        plans = self.e["plans"]
        for pl in plans:
            if pl["type"] != "plan": raise Erreur(f"{pl['id']} : type plan seulement")
            if not (pl.get("visage") or pl.get("fixe")): raise Erreur(f"{pl['id']} : visage ou fixe")
            for b in pl.get("textes", []):
                if sum(b.get("lignes", [b["mots"][1] - b["mots"][0]])) != b["mots"][1] - b["mots"][0]:
                    raise Erreur(f"{pl['id']} : « lignes » ne fait pas le compte de mots de {b['mots']}")
        if plans[0]["bb"] != self.DROPF: raise Erreur("la longue pose est un seul plan, du début au drop")
        if self.DROP < 4.0: raise Erreur(f"longue pose de {self.DROP:.1f} s : 4 s au moins")

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]; frames = []
        raw, views = self.cadrer(pl, haut=0.15)
        if pl.get("en_haut"):                                            # cadre calé en haut de la zone : tout l'air au-dessus du crâne
            z = pl.get("zone") or self.sources(pl["src"]).get("zone", [0, 0, 1920, 1080])
            views = [(cx, z[1] + v / 2, v) for cx, cy, v in views]
        cartons = self.cartons(pl); fin = self.fin(pl) if pl.get("lignes") else None
        for i in range(n):
            t = (a + i) / FPS
            img = nb(crop_916(raw[i], *views[i]), np.random.default_rng(skey(pl["id"]) * 1000 + i))
            for c in cartons:
                if c["t0"] - 1e-3 <= t < c["t1"]: img = poser(img, c["lignes"], t)
            if fin: img = poser(img, fin, t)
            if a == self.DROPF and i < 4: img = np.clip(img + (1 - i / 4) ** 2 * 0.35, 0, 1)   # flash blanc court sur le drop
            if dernier and n - i <= FONDU: img = img * (n - i - 1) / FONDU
            frames.append(img)
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:6} {n:3} im  vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}")


if __name__ == "__main__":
    socle.lancer(LonguePose, sys.argv[1:], __doc__)
