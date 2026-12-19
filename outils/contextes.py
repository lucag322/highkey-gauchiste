#!/usr/bin/env python3
"""Générateur des styles portrait et aura couleur multi-contextes : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (v2 du lot 9, P4 P5 M4 M5, après « trop sobre » de Luca le 30/10 ; modèle lot9 P5 Guiraud) : hook en voix
synchro sur un seul plan qui pousse lentement, punch-in sur les accents de la voix, sous-titres blancs façon TikTok ; au drop,
flash puis la figure dans plusieurs contextes (meeting, plateau, rue, hémicycle…) coupés sur les frappes, fouetté sur les 3
premières images de chaque plan, flash doux sur les coupes, punch-in sur les frappes fortes ; image toujours en couleur avec
glow de la couleur prise dans les images ; après le drop, mots power tirés de la phrase (groupes complets, dans l'ordre, ligne
du mot-clé en rouge), un groupe par plan ; dernier plan sans texte, fondu au noir. 15 s max.

Usage : python contextes.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=A,B]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> (ralentis déjà interpolés) puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  style (« Portrait » ou « Aura couleur multi-contextes ») ;
  mots écrits comme dans les sous-titres (casse et ponctuation normales) ;
  glow "#RRGGBB" (couleur prise dans les images) ;
  textes [{mots: [i0, i1], lignes [nb de mots par ligne…]}] au niveau de l'edit : sous-titres de la phrase, un groupe à la
    fois, de son premier mot au groupe suivant ou au drop ;
  power {police: arial-black (abîmée, ombre) | impact (contour, ombre, halo du glow)} (défaut arial-black) ;
  sources {CLE: {…, zone [x0,y0,x1,y1]}} : partie utilisable de l'image 1920×1080, sans logo, bandeau ni sous-titre incrusté ;
  plans, chacun : id, type (plan), fin, pourquoi, src, t (« synchro » ou temps source), visage [x,y] ou fixe [x,y], vh,
    zoom [début, fin] (défaut [1, 1.04]), dx, haut (défaut 0.16), ralenti, zone, punch [temps timeline…], expo (défaut 1),
    bloom (force du glow, défaut 1), power [[texte, blanc | rouge, taille max], …] (mots power du plan, après le drop).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools
import socle
from socle import Edit, Erreur, W, H, FPS, hexc, write_mov, crop_916
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from fx import vignette, grain, gblur, motion_blur, ease_out

COULEURS = {"blanc": (255, 255, 255), "rouge": (0xE4, 0x00, 0x2B)}
F_SOUS = "/Users/luca.grousset/Library/Fonts/Inter-VariableFont_opsz,wght.ttf"
F_POWER = {"arial-black": "/System/Library/Fonts/Supplemental/Arial Black.ttf", "impact": "/System/Library/Fonts/Supplemental/Impact.ttf"}
SOUS_PX, SOUS_Y0, SOUS_LH = 70, int(H * 0.58), 90               # sous le visage, dans la zone sûre TikTok
POWER_YC, POWER_MAXW = 0.60, 0.62 * W
FONDU = 18                                                      # images de fondu au noir à la fin (0,6 s)


# ---------------- image ----------------
VIG = vignette(np.ones((H, W, 3), np.float32), strength=0.32, power=2.2)
def couleur(img, glow, expo=1.0, bloom=1.0):
    """Glow couleur, jamais de N&B : contraste doux, couleurs plus riches, bloom teinté, noirs levés chauds, vignette, grain fin."""
    x = np.clip(img * expo, 0, 1) ** 0.90
    x = x * x * (3 - 2 * x) * 0.25 + x * 0.75
    lum = x @ np.array([0.114, 0.587, 0.299], np.float32)
    x = lum[..., None] + (x - lum[..., None]) * 1.18
    hi = np.clip((x - 0.55) / 0.45, 0, 1)
    x = x + (gblur(hi, 20) * 0.45 + gblur(hi, 60) * 0.20) * bloom * glow
    x = x + (1 - x) * np.array([0.06, 0.05, 0.10], np.float32) * 0.45
    return grain(np.clip(x, 0, 1) * VIG, 0.012, 1.4)


# ---------------- sous-titres (Inter gras, contour fin + ombre douce) ----------------
@functools.lru_cache(None)
def inter(px, poids=700):
    f = ImageFont.truetype(F_SOUS, px)
    try: f.set_variation_by_axes([32, poids])
    except Exception: pass
    return f

@functools.lru_cache(None)
def calque_sous(lignes, px=SOUS_PX, poids=700, y0=SOUS_Y0, lh=SOUS_LH, couleur=(255, 255, 255)):
    """Lignes centrées façon sous-titres TikTok (Inter, contour fin, ombre douce), réduites pour tenir dans 56 % de la largeur."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dr = ImageDraw.Draw(lay)
    sh = Image.new("L", (W, H), 0); ds = ImageDraw.Draw(sh); y = y0
    for txt in lignes:
        p = px; f = inter(p, poids)
        while dr.textlength(txt, font=f) > 0.56 * W: p -= 2; f = inter(p, poids)
        ds.text((W / 2, y), txt, font=f, anchor="ma", fill=200, stroke_width=4, stroke_fill=200)
        dr.text((W / 2, y), txt, font=f, anchor="ma", fill=couleur + (255,), stroke_width=2, stroke_fill=(20, 20, 20, 255)); y += lh
    return np.asarray(sh.filter(ImageFilter.GaussianBlur(6)), np.float32)[..., None] / 255, np.asarray(lay, np.float32) / 255

def poser_sous(img, calque, a=1.0):
    m, t = calque; out = img * (1 - 0.80 * a * m); al = t[..., 3:4] * a
    return out * (1 - al) + t[..., [2, 1, 0]] * al


# ---------------- mots power ----------------
@functools.lru_cache(None)
def police_power(nom, px): return ImageFont.truetype(F_POWER[nom], max(8, int(px)))

@functools.lru_cache(None)
def calque_power(lignes, nom):
    """Chaque ligne à sa taille (la plus grande qui tient dans 62 % de la largeur, plafonnée). Renvoie alpha, ombre, couleurs, halo."""
    fs = []
    for l, _, cap in lignes:
        size = cap
        while police_power(nom, size).getlength(l) > POWER_MAXW: size -= 4
        fs.append(police_power(nom, size))
    gap = 22 if nom == "arial-black" else 10
    boxes = [ImageDraw.Draw(Image.new("L", (8, 8))).textbbox((0, 0), l, font=f) for (l, _, _), f in zip(lignes, fs)]
    y = H * POWER_YC - (sum(b[3] - b[1] for b in boxes) + gap * (len(lignes) - 1)) / 2
    cols = np.zeros((H, W, 3), np.float32); A = np.zeros((H, W), np.float32); S = np.zeros((H, W), np.float32)
    for (l, col, _), f, (x0, y0, x1, y1) in zip(lignes, fs, boxes):
        im = Image.new("L", (W, H), 0); st = Image.new("L", (W, H), 0); pos = ((W - (x1 - x0)) / 2 - x0, y - y0)
        ImageDraw.Draw(im).text(pos, l, font=f, fill=255)
        if nom == "impact": ImageDraw.Draw(st).text(pos, l, font=f, fill=255, stroke_width=5, stroke_fill=255)
        y += (y1 - y0) + gap
        a = np.asarray(im, np.float32) / 255; A = np.maximum(A, a); S = np.maximum(S, np.asarray(st, np.float32) / 255)
        cols[a > 0] = np.array(COULEURS[col][::-1], np.float32) / 255
    if nom == "arial-black":                                       # lettres abîmées (trous, usure, bord rugueux), ombre douce
        rng = np.random.default_rng(sum(map(ord, "".join(l for l, _, _ in lignes))))
        n1 = cv2.GaussianBlur(rng.random((H, W)).astype(np.float32), (0, 0), 2.2)
        n2 = cv2.resize(cv2.GaussianBlur(rng.random((H // 8, W // 8)).astype(np.float32), (0, 0), 1.5), (W, H))
        trous = np.clip((n1 - 0.535) * 30, 0, 1); usure = np.clip((n2 - 0.56) * 6, 0, 0.55)
        bord = np.clip((cv2.GaussianBlur(A, (0, 0), 3.0) + (n1 - 0.5) * 0.9 - 0.45) * 6, 0, 1)
        return np.clip(A * bord * (1 - trous) * (1 - usure), 0, 1), np.clip(cv2.GaussianBlur(A, (0, 0), 14) * 1.1, 0, 0.85), cols, None
    return A, np.clip(np.maximum(S * 0.85, gblur(A, 18) * 1.2), 0, 0.9), cols, np.clip(gblur(A, 10) * 1.5, 0, 1)   # impact : contour, halo

def poser_power(img, lignes, nom, i, glow):
    alpha, sh, cols, halo = calque_power(lignes, nom)
    e = ease_out(min((i + 1) / 3.0, 1.0)); sc = 1.10 - 0.10 * e                # entrée sèche, léger rebond d'échelle
    if sc != 1.0:
        M = cv2.getRotationMatrix2D((W / 2, H * POWER_YC), 0, sc)
        alpha, sh, cols = (cv2.warpAffine(x, M, (W, H)) for x in (alpha, sh, cols))
        if halo is not None: halo = cv2.warpAffine(halo, M, (W, H))
    img = img * (1 - sh[..., None] * e)
    if halo is not None: img = img + halo[..., None] * e * glow * 0.55
    return img * (1 - alpha[..., None] * e) + cols * alpha[..., None] * e


# ---------------- l'edit ----------------
class Contextes(Edit):
    MAX_S = 15.0
    SOUS_VOIX_DB = -9
    DEBUT_DB = -9
    PASSE_BAS_HZ = 450
    FONDU_S = 1.2

    def __init__(self, chemin):
        super().__init__(chemin)
        self.STYLE = self.e["style"]; self.glow = hexc(self.e["glow"]); self.police = self.e.get("power", {}).get("police", "arial-black")
        self.sous = []
        for b in self.e.get("textes", []):
            i0, i1 = b["mots"]; mots = [m for m, _ in self.mots[i0:i1]]; lignes, k = [], 0
            for nb in b.get("lignes", [i1 - i0]): lignes.append(" ".join(mots[k:k + nb])); k += nb
            self.sous.append(dict(lignes=tuple(lignes), t0=self.mots[i0][1]))
        for c, d in zip(self.sous, self.sous[1:] + [None]): c["t1"] = d["t0"] if d else self.DROP

    def verifier_style(self):
        if self.e.get("style") not in ("Portrait", "Aura couleur multi-contextes"): raise Erreur("style : Portrait ou Aura couleur multi-contextes")
        if not self.e.get("glow"): raise Erreur("glow : couleur prise dans les images (#RRGGBB)")
        if self.e.get("power", {}).get("police", "arial-black") not in F_POWER: raise Erreur("power.police : arial-black ou impact")
        for b in self.e.get("textes", []):
            if sum(b.get("lignes", [0])) not in (0, b["mots"][1] - b["mots"][0]): raise Erreur(f"sous-titre {b['mots']} : « lignes » ne fait pas le compte de mots")
        plans = self.e["plans"]
        for pl in plans:
            if pl["type"] != "plan": raise Erreur(f"{pl['id']} : type plan seulement")
            if not (pl.get("visage") or pl.get("fixe")): raise Erreur(f"{pl['id']} : visage ou fixe")
            if pl.get("power") and pl["bb"] <= self.DROPF: raise Erreur(f"{pl['id']} : mots power après le drop seulement")
            for l in pl.get("power", []):
                if l[1] not in COULEURS: raise Erreur(f"{pl['id']} : couleur {l[1]} (blanc ou rouge)")
        if plans[-1].get("power"): raise Erreur("le dernier plan reste sans texte")

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; k = self.e["plans"].index(pl); dernier = pl is self.e["plans"][-1]; frames = []
        raw, views = self.cadrer(pl, haut=0.16)
        punchs = [p * FPS for p in pl.get("punch", [])]
        power = tuple(tuple(l) for l in pl.get("power", []))
        for i in range(n):
            f = a + i; t = f / FPS; cx, cy, vh = views[i]
            img = couleur(crop_916(raw[i], cx, cy, vh), self.glow, pl.get("expo", 1.0), pl.get("bloom", 1.0))
            if a >= self.DROPF and i < 3: img = motion_blur(img, [180, 80, 25][i] * (1 if k % 2 else -1), 0, steps=16)   # fouetté
            if a == self.DROPF:                                          # flash sur le drop (4 images)
                fl = max(0.0, 0.75 * (1 - i / FPS / 0.13)); img = img + (1 - img) * fl * np.array([0.92, 0.94, 1.0], np.float32)
            elif a > self.DROPF:                                         # flash doux sur les autres coupes
                fl = max(0.0, 0.35 * (1 - i / FPS / 0.10)); img = img + (1 - img) * fl
            if any(0 <= f - p < 0.07 * FPS for p in punchs): img = img + (1 - img) * 0.12   # petit flash sur le punch-in
            if dernier and i >= n - FONDU: img = img * (n - i) / FONDU
            sous = [c for c in self.sous if c["t0"] - 1e-3 <= t < c["t1"]]
            if sous: img = poser_sous(img, calque_sous(sous[0]["lignes"]))
            if power: img = poser_power(img, power, self.police, i, self.glow)
            frames.append(img)
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:5} {n:3} im  vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}"
              + (f", ralenti {pl['ralenti']} %" if pl.get("ralenti") else ""))


if __name__ == "__main__":
    socle.lancer(Contextes, sys.argv[1:], __doc__)
