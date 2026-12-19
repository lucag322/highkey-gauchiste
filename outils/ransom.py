#!/usr/bin/env python3
"""Générateur du style collage ransom-note : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (fiche inspi abdulelsayed + retours de Luca du 30/10, tous lots) : fonds de couleur unie (crème, noir,
rouge), photos N&B scotchées aux bords déchirés, figure détourée en N&B avec écho rouge décalé, mots en lettres découpées
qui tombent quand la figure les prononce, bandes déchirées qui claquent sur les frappes avant ET après le drop, flash de
3 images au drop, vidéo vivante qui saute sur les kicks avec punch-in sur les frappes fortes après le drop, carton final. Jamais : thème décoratif, autre palette,
silhouette en aplat blanc. Mécanique reprise de lot9 R26 (validé v3).

Usage : python ransom.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=A1,C2]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json (lu par hd.py),
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  lettres [MOT…] (mots en lettres découpées une par une) ;
  plans, chacun : type (figure | photos | carton), fond (creme | noir | rouge), bandes (nombre de bandes déchirées) ;
    textes [{mots: [i0, i1], y, h}] (une ligne, mots i0 à i1-1, chaque mot tombe à son temps) ;
    figure : src, t (« synchro » ou temps source), cadre [x0,y0,x1,y1] en 1920×1080, pt [x,y] (point dans le cadre, 0-1),
      echelle [début, fin], cx (x source du centre de la figure), leve (px, bord bas déchiré) ;
    photos : photos [{src, t (« synchro » ou temps source), cadre, largeur, centre [x,y], angle, punch [timeline…], pousse,
      figure (true si la photo montre la figure : remplace un plan détouré quand la découpe saute, foule serrée)}] ;
    carton : lignes [texte, …] (Mélenchon : « JEAN-LUC MÉLENCHON » puis « 2027 »).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
import socle
from socle import Edit, Erreur, W, H, FPS, fr, hexc, rgb, skey, paste, pop, jit, write_mov
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from decoupe import masques as decoupe_masques, controle, planche, bas_dechire

# Palette de référence, fixe : pas de couleurs inventées (Luca, 30/10).
CREME, NOIR, ROUGE, BLANC = "#EDE7D9", "#111111", "#D7141A", "#FAF8F2"
FONDS = {"creme": CREME, "noir": NOIR, "rouge": ROUGE}
XMIN, XMAX, YMIN, YMAX = 0.19 * W, 0.81 * W, 0.13 * H, 0.74 * H   # zone sûre TikTok (0,17-0,83 / 0,12-0,75) + marge


# ---------------- polices et morceaux découpés ----------------
S = "/System/Library/Fonts/Supplemental/"
FONTS = [(S + "Arial Black.ttf", 0), (S + "Georgia Bold.ttf", 0), (S + "Impact.ttf", 0), (S + "DIN Condensed Bold.ttf", 0),
         (S + "Rockwell.ttc", 2), (S + "Didot.ttc", 2), (S + "Bodoni 72.ttc", 2), (S + "Futura.ttc", 4), (S + "BigCaslon.ttf", 0),
         (S + "Copperplate.ttc", 1), (S + "Courier New Bold.ttf", 0), (S + "AmericanTypewriter.ttc", 1), ("/System/Library/Fonts/Avenir Next Condensed.ttc", 8)]
CONDENSED = [(S + "Impact.ttf", 0), (S + "DIN Condensed Bold.ttf", 0), (S + "Futura.ttc", 4), ("/System/Library/Fonts/Avenir Next Condensed.ttc", 8), (S + "Rockwell.ttc", 2)]
FIMP = (S + "Impact.ttf", 0)
STYLES = [(rgb(CREME), rgb(NOIR)), (rgb(NOIR), rgb(CREME)), (rgb(ROUGE), rgb(CREME)), (rgb(CREME), rgb(ROUGE)), (rgb(BLANC), rgb(NOIR)),
          (rgb(NOIR), rgb(ROUGE))]
_fc = {}
def font(spec, size):
    if (spec, size) not in _fc: _fc[spec, size] = ImageFont.truetype(spec[0], size, index=spec[1])
    return _fc[spec, size]

def chip(txt, h, rng, styles, rot=None):
    """Un morceau découpé : rectangle irrégulier de couleur unie + texte, RGBA PIL, légèrement penché."""
    bg, fg = styles[rng.integers(len(styles))]
    fspec = CONDENSED[rng.integers(len(CONDENSED))] if len(txt) >= 7 else FONTS[rng.integers(len(FONTS))]
    f = font(fspec, int(h * 0.80))
    x0, y0, x1, y1 = f.getbbox(txt, anchor="ls"); cap = f.getbbox("H", anchor="ls")
    tw, th = x1 - x0, max(y1, 0) - min(y0, cap[1])
    px, py = int(h * (0.08 if len(txt) == 1 else 0.16)), int(h * 0.10)
    w_, h_ = tw + 2 * px, th + 2 * py
    im = Image.new("RGBA", (w_ + 12, h_ + 12), (0, 0, 0, 0)); j = lambda: rng.integers(-4, 5)
    poly = [(6 + j(), 6 + j()), (6 + w_ + j(), 6 + j()), (6 + w_ + j(), 6 + h_ + j()), (6 + j(), 6 + h_ + j())]
    d = ImageDraw.Draw(im); d.polygon(poly, fill=bg + (255,))
    d.text((6 + px - x0, 6 + py - min(y0, cap[1])), txt, font=f, fill=fg + (255,), anchor="ls")
    return im.rotate(rot if rot is not None else rng.uniform(-4, 4), resample=Image.BICUBIC, expand=True)

def word_img(word, h, rng, styles, letters):
    if not letters: return chip(word, h, rng, styles)
    parts = [chip(c, h * rng.uniform(0.92, 1.06), rng, styles, rot=rng.uniform(-7, 7)) for c in word if c != " "]
    wsum = sum(p.width for p in parts) - 12 * (len(parts) - 1) + (int(h * 0.25) if " " in word else 0); hh = max(p.height for p in parts) + 10
    im = Image.new("RGBA", (wsum, hh), (0, 0, 0, 0)); x = 0; k = 0
    for c in word:
        if c == " ": x += int(h * 0.25); continue
        p = parts[k]; k += 1
        im.alpha_composite(p, (x, (hh - p.height) // 2 + int(rng.integers(-5, 6)))); x += p.width - 12
    return im

def shadowed(im):
    a = np.asarray(im)[..., 3].astype(np.float32) / 255
    out = np.zeros((im.height + 12, im.width + 12, 4), np.float32)
    out[9:9 + im.height, 7:7 + im.width, 3] = cv2.GaussianBlur(a, (0, 0), 3) * 0.55
    rgb_ = np.asarray(im)[..., :3][..., ::-1].astype(np.float32) / 255
    out[:im.height, :im.width, :3] = out[:im.height, :im.width, :3] * (1 - a[..., None]) + rgb_ * a[..., None]
    out[:im.height, :im.width, 3] = a + out[:im.height, :im.width, 3] * (1 - a)
    return out

def ligne_mots(mots, y, h, seed, fond, lettres):
    """Une ligne de mots découpés [(MOT, t)] centrée, réduite si trop large ; jamais hors de la zone sûre."""
    rng = np.random.default_rng(seed)
    styles = [st for st in STYLES if st[0] != rgb(FONDS[fond])]   # un morceau ne se confond jamais avec le fond
    imgs = [shadowed(word_img(m, h, rng, styles, m in lettres)) for m, _ in mots]
    gap = 8; tot = sum(i.shape[1] for i in imgs) + gap * (len(imgs) - 1)
    sc = min(1.0, (XMAX - XMIN - 30) / tot); lh = max(i.shape[0] for i in imgs) * sc
    x = min(max(W / 2 - tot * sc / 2 + rng.uniform(-14, 14), XMIN + 4), XMAX - 4 - tot * sc)
    pieces = []
    for (m, t), im in zip(mots, imgs):
        if sc < 1: im = cv2.resize(im, (int(im.shape[1] * sc), int(im.shape[0] * sc)), interpolation=cv2.INTER_AREA)
        pieces.append((im, x + im.shape[1] / 2, y + lh / 2, t)); x += im.shape[1] + gap * sc
    for im, cx, cy, _ in pieces:
        if not (XMIN - 2 <= cx - im.shape[1] / 2 and cx + im.shape[1] / 2 <= XMAX + 2 and YMIN - 2 <= cy - im.shape[0] / 2
                and cy + im.shape[0] / 2 <= YMAX + 2):
            raise Erreur(f"texte hors de la zone sûre TikTok (y={y}, h={h}) : baisser h ou déplacer y")
    return pieces

def gros_texte(lignes, y0):
    """Lignes du carton ; une ligne qui deviendrait trop petite passe à un mot par ligne. La dernière est en rouge."""
    maxw = (XMAX - XMIN) * 0.86
    def taille(txt):
        size = 260
        while font(FIMP, size).getlength(txt) > maxw - 44: size -= 4
        return size
    rouge = len(lignes) - 1 if len(lignes) > 1 else None
    etalees = []
    for k, txt in enumerate(lignes):
        morceaux = txt.split() if taille(txt) < 180 and " " in txt else [txt]
        etalees += [(m, k == rouge) for m in morceaux]
    pieces = []; y = y0
    for txt, est_rouge in etalees:
        size = taille(txt); f = font(FIMP, size)
        x0, yb, x1, y1 = f.getbbox(txt)
        im = Image.new("RGBA", (x1 - x0 + 24, y1 - yb + 24), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((12 - x0, 12 - yb), txt, font=f, fill=rgb(ROUGE if est_rouge else NOIR) + (255,))
        a = np.dstack([np.asarray(im)[..., :3][..., ::-1], np.asarray(im)[..., 3]]).astype(np.float32) / 255
        pieces.append((a, W / 2, y + a.shape[0] / 2)); y += a.shape[0] - 6
    return pieces


# ---------------- compositing ----------------
def bruit(w, h, base, seed, k1=0.035, k2=0.03):
    rng = np.random.default_rng(seed)
    n = cv2.resize(rng.standard_normal((max(2, h // 40), max(2, w // 40))).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    n2 = cv2.GaussianBlur(rng.standard_normal((h, w)).astype(np.float32), (0, 0), 1.1)
    return np.clip(hexc(base)[None, None, :] * (1 + k1 * n[..., None] + k2 * n2[..., None]), 0, 1).astype(np.float32)

_fonds = {}
def fond(nom):
    """Papier de couleur unie : grain et deux plis, rien d'autre."""
    if nom not in _fonds:
        img = bruit(W, H, FONDS[nom], len(_fonds) + 3, 0.04, 0.04)
        m = np.zeros((H, W), np.float32)
        cv2.line(m, (0, int(H * 0.62)), (W, int(H * 0.48)), 1.0, 2, cv2.LINE_AA); cv2.line(m, (int(W * 0.3), 0), (int(W * 0.42), H), 0.7, 2, cv2.LINE_AA)
        _fonds[nom] = np.clip(img + cv2.GaussianBlur(m, (0, 0), 1.5)[..., None] * 0.10, 0, 1)
    return _fonds[nom].copy()

VIG = None
def finir(img, f):
    global VIG
    if VIG is None:
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2) / np.sqrt(2)
        VIG = (1 - 0.24 * np.clip(r, 0, 1) ** 2.4)[..., None].astype(np.float32)
    g = cv2.resize(np.random.default_rng(1000 + f).standard_normal((H // 2, W // 2)).astype(np.float32), (W, H))[..., None] * 0.026
    return np.clip(img * VIG + g, 0, 1)

def torn_mask(h, w, rng, rough=7, step=14, inset=8):
    pts = []
    for x in np.arange(inset, w - inset, step): pts.append((x, inset + rng.uniform(-rough, rough)))
    for y in np.arange(inset, h - inset, step): pts.append((w - inset + rng.uniform(-rough, rough), y))
    for x in np.arange(w - inset, inset, -step): pts.append((x, h - inset + rng.uniform(-rough, rough)))
    for y in np.arange(h - inset, inset, -step): pts.append((inset + rng.uniform(-rough, rough), y))
    m = np.zeros((h, w), np.float32); cv2.fillPoly(m, [np.array(pts, np.int32)], 1.0, lineType=cv2.LINE_AA)
    return m

def scotch(w, h, rng):
    m = np.ones((h, w), np.float32)
    for y in range(h):
        a, b = int(rng.integers(0, 7)), int(rng.integers(0, 7)); m[y, :a] = 0; m[y, w - b:] = 0
    col = np.array([0.86, 0.90, 0.92], np.float32)[None, None, :] * (1 + 0.04 * rng.standard_normal((h, w, 1)).astype(np.float32))
    return np.dstack([col, m * 0.70]).astype(np.float32)

def ombre(body, m, dx=8, dy=10, s=3, k=0.45):
    h, w = m.shape; out = np.zeros((h + 16, w + 16, 4), np.float32)
    out[dy:dy + h, dx:dx + w, 3] = cv2.GaussianBlur(m, (0, 0), s) * k
    out[:h, :w, :3] = body * m[..., None]; out[:h, :w, 3] = np.maximum(m, out[:h, :w, 3])
    return out

def bandes(pl):
    """Bandes de papier déchiré de couleur unie, jamais de la couleur du fond."""
    rng = np.random.default_rng(skey(pl["id"]) + 5); out = []
    zones = [(150, 470), (930, 560), (540, 300), (120, 1250), (960, 1320), (230, 900), (880, 1050), (800, 220), (300, 1600), (540, 1720)]
    couleurs = [c for c in (CREME, NOIR, ROUGE, BLANC) if c != FONDS[pl["fond"]]]
    for k in range(pl.get("bandes", 0)):
        w, h = int(rng.uniform(400, 700)), int(rng.uniform(90, 180))
        body = np.ones((h, w, 3), np.float32) * hexc(couleurs[(k + skey(pl["id"])) % len(couleurs)])[None, None, :]
        body = np.clip(body * (1 + 0.035 * cv2.GaussianBlur(rng.standard_normal((h, w)).astype(np.float32), (0, 0), 1.5))[..., None], 0, 1)
        cx, cy = zones[(k + skey(pl["id"])) % 3] if k < 3 else zones[(k * 3 + skey(pl["id"])) % len(zones)]
        out.append(dict(img=ombre(body, torn_mask(h, w, rng, rough=10, step=12)), cx=cx + rng.uniform(-60, 60),
                        cy=cy + rng.uniform(-60, 60), ang=rng.uniform(-28, 28), k=k))
    return out

LW = np.array([0.0722, 0.7152, 0.2126], np.float32)
def nb(x, gamma=0.75, contraste=1.0):
    """N&B contrasté, noirs et blancs de la palette (jamais du noir pur ni du blanc pur)."""
    L = x @ LW; lo, hi = np.percentile(L, 1), np.percentile(L, 99.5)
    L = np.clip(((L - lo) / max(hi - lo, 0.05) - 0.5) * contraste + 0.5, 0, 1) ** gamma
    a, b = hexc(NOIR), hexc(BLANC)
    return (a[None, None, :] + (b - a)[None, None, :] * L[..., None]).astype(np.float32)

class Photo:
    """Photo N&B (vidéo vivante) : bord blanc déchiré, scotch, ombre ; saute sur les frappes avant le drop."""
    def __init__(self, frames, box, width, center, angle, f0, key, border=16):
        self.frames, self.box, self.width, self.center, self.angle, self.f0, self.key = frames, box, width, center, angle, f0, key
        x0, y0, x1, y1 = box; self.h = int(round(width * (y1 - y0) / (x1 - x0))); self.b = border
        rng = np.random.default_rng(skey(key)); M = self.M = 40
        hh, ww = self.h + 2 * border, width + 2 * border
        self.mask = torn_mask(hh, ww, rng, rough=6, step=11, inset=3)
        sh = np.zeros((hh + 2 * M, ww + 2 * M), np.float32); sh[M + 9:M + 9 + hh, M + 7:M + 7 + ww] = self.mask * 0.5
        self.shadow = cv2.GaussianBlur(sh, (0, 0), 4)
        self.tapes = []
        for pos in ((M + int(rng.uniform(-10, 30)), M - 12), (M + ww - int(rng.uniform(90, 140)), M + hh - 26)):
            t = scotch(int(rng.uniform(110, 150)), 38, rng); ta = rng.uniform(-40, -25)
            R = cv2.getRotationMatrix2D((t.shape[1] / 2, t.shape[0] / 2), ta, 1.0)
            c = np.abs(R[:, :2]) @ np.array([t.shape[1], t.shape[0]]); R[0, 2] += c[0] / 2 - t.shape[1] / 2; R[1, 2] += c[1] / 2 - t.shape[0] / 2
            self.tapes.append((cv2.warpAffine(t, R, (int(c[0]), int(c[1]))), pos))
    def rgba(self, i, z=1.0, focus=None):
        x0, y0, x1, y1 = self.box; b, M = self.b, self.M
        if z > 1.0001:                                         # punch-in : cadre source resserré autour du point focal
            fx, fy = focus or ((x0 + x1) / 2, (y0 + y1) / 2); w2, h2 = (x1 - x0) / z, (y1 - y0) / z
            nx0 = min(max(fx - (fx - x0) / z, x0), x1 - w2); ny0 = min(max(fy - (fy - y0) / z, y0), y1 - h2)
            sub = self.frames[i][int(ny0):int(ny0 + h2), int(nx0):int(nx0 + w2)]
        else: sub = self.frames[i][y0:y1, x0:x1]
        c = cv2.resize(nb(sub), (self.width, self.h), interpolation=cv2.INTER_AREA if z <= 1.0001 else cv2.INTER_CUBIC)
        hh, ww = self.h + 2 * b, self.width + 2 * b
        out = np.zeros((hh + 2 * M, ww + 2 * M, 4), np.float32); out[..., 3] = self.shadow
        body = np.ones((hh, ww, 3), np.float32) * hexc(BLANC); body[b:b + self.h, b:b + self.width] = c
        reg = out[M:M + hh, M:M + ww]; reg[..., :3] = body * self.mask[..., None]; reg[..., 3] = np.maximum(self.mask, reg[..., 3])
        for t, (tx, ty) in self.tapes:
            th, tw = t.shape[:2]; sub = out[max(0, ty):max(0, ty) + th, max(0, tx):max(0, tx) + tw]; tt = t[:sub.shape[0], :sub.shape[1]]
            ta = tt[..., 3:4]; sub[..., :3] = sub[..., :3] * (1 - ta) + tt[..., :3] * ta; sub[..., 3] = np.maximum(sub[..., 3], tt[..., 3])
        return out

def sticker(m, r=7):
    return cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))

def fill_fig(crop, m):
    """Trous fermés bouchés (bord bas compté comme fermé), repeint là où la personne n'est pas franche, alpha net."""
    t = (m > 0.5).astype(np.uint8); h, w = t.shape
    pad = np.zeros((h + 2, w + 2), np.uint8); pad[1:-1, 1:-1] = t; pad[-1, :] = 1
    ff = (1 - pad).copy(); cv2.floodFill(ff, np.zeros((h + 4, w + 4), np.uint8), (0, 0), 2)
    tf = (t | (ff[1:-1, 1:-1] == 1)).astype(np.uint8)
    reg = ((cv2.erode(tf, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))) > 0) & (m < 0.92)).astype(np.uint8)
    if reg.sum():
        reg = cv2.dilate(reg, np.ones((5, 5), np.uint8)) & tf
        crop = cv2.inpaint((np.clip(crop, 0, 1) * 255).astype(np.uint8), reg, 6, cv2.INPAINT_TELEA).astype(np.float32) / 255
    return crop, np.clip((cv2.GaussianBlur(tf.astype(np.float32), (0, 0), 1.1) - 0.5) * 2.4 + 0.5, 0, 1)

_carton = None
def carton():
    """Grand papier crème déchiré pour le carton final, scotché aux quatre coins."""
    global _carton
    if _carton is None:
        rng = np.random.default_rng(5); w, h = 900, 760
        _carton = ombre(bruit(w, h, CREME, 55), torn_mask(h, w, rng, rough=9, step=12), dx=10, dy=12, s=5, k=0.5)
    return _carton
SCOTCH_CARTON = [scotch(170, 46, np.random.default_rng(40 + j)) for j in range(4)]


# ---------------- l'edit ----------------
class Ransom(Edit):
    STYLE = "Collage ransom-note"

    def __init__(self, chemin):
        self.lettres = set(json.loads(Path(chemin).read_text()).get("lettres", []))
        super().__init__(chemin)

    def verifier_style(self):
        """Règles du ransom-note (Luca, 30/10)."""
        plans = self.e["plans"]
        if plans[-1]["type"] != "carton": raise Erreur("le dernier plan est le carton final")
        for pl in plans:
            avant = pl["bb"] <= self.DROPF
            if pl["fond"] not in FONDS: raise Erreur(f"{pl['id']} : fond {pl['fond']} (crème, noir ou rouge seulement)")
            if avant:
                for ph in pl.get("photos", []):
                    if ph["largeur"] < 0.85 * W: raise Erreur(f"{pl['id']} : avant le drop, photos d'au moins 85 % de la largeur ({int(0.85 * W)} px)")
        montre = lambda pl: pl["type"] == "figure" or any(ph.get("figure") for ph in pl.get("photos", []))
        if not any(montre(pl) for pl in plans if pl["bb"] <= self.DROPF):
            raise Erreur("la figure est visible avant le drop (un plan « figure » ou une photo marquée « figure »)")

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; frames = []; apres = a >= self.DROPF
        beats = self.battements(); nbeat = lambda f: sum(1 for b in beats if b <= f); k0 = nbeat(a)
        txt = []
        for bi, b in enumerate(pl.get("textes", [])):
            mots = self.mots[b["mots"][0]:b["mots"][1]]
            p = ligne_mots(mots, b["y"], b.get("h", 180), skey(pl["id"]) * 7 + bi, pl["fond"], self.lettres)
            txt += [(im, cx, cy, min(max(t, a / FPS), pl["bb"] / FPS - 0.12)) for im, cx, cy, t in p]
        photos = []
        for j, ph in enumerate(pl.get("photos", [])):
            if ph["t"] == "synchro":                              # même moment que la voix
                v = self.e["voix"]; ph["t"] = v["in"] + a / FPS - v["a"]; ph["synchro"] = True
            p = Photo(self.images(ph["src"], ph["t"], n), ph["cadre"], ph["largeur"], ph["centre"], ph.get("angle", 0.0), a, (pl["id"], j))
            p.punch = [fr(x) for x in ph.get("punch", [])]; p.focus = ph.get("focus"); p.pousse = ph.get("pousse", 0.0); photos.append(p)
        st = bandes(pl)
        if pl["type"] == "figure":
            raw = self.images(pl["src"], pl["t"], n)
            ms = decoupe_masques(raw, pl["cadre"], pl["pt"], str(self.cache / ("perso/%s_%.3f_%d_%s" % (pl["id"], pl["t"], n, "-".join(map(str, pl["cadre"]))))))   # cadre dans la clé : un recadrage refait la découpe
            cs = [controle(m) for m in ms]; pl["_controle"] = {k: max(c[k] for c in cs) for k in ("gauche", "droite", "haut", "morceaux", "bas_net")}
            if pl.get("leve"): ms = [bas_dechire(m, seed=skey(pl["id"])) for m in ms]
            x0, y0, x1, y1 = pl["cadre"]
            (self.d / "planches").mkdir(exist_ok=True)
            remplis = [fill_fig(raw[i][y0:y1, x0:x1], ms[i]) for i in range(n)]
            planche([r for r in raw], [fm for _, fm in remplis], pl["cadre"], str(self.d / f"planches/decoupe-{pl['id']}.png"))
        for i in range(n):
            f = a + i; u = i / max(n - 1, 1); kb = nbeat(f) - k0
            img = fond(pl["fond"])
            for s in st:                                       # une couche de plus à chaque frappe, avant comme après le drop (Luca, 30/10)
                if s["k"] <= kb + 2:
                    dx, dy, da = jit((pl["id"], "s", s["k"]), nbeat(f), amp=6, ang=1.2)
                    kk = k0 + s["k"] - 3
                    sc = pop(f, beats[kk] if s["k"] > 2 and 0 <= kk < len(beats) else a, n=4, amp=0.08) or 1.0
                    paste(img, s["img"], s["cx"] + dx, s["cy"] + dy, sc, s["ang"] + da)
            for p in photos:
                if apres:                                      # vidéo vivante : poussée lente, punch-in sur les frappes fortes, la photo saute sur chaque kick
                    z = 1 + p.pousse * u + sum(0.09 * min(1.0, (f - pf + 1) / 3) for pf in p.punch if f >= pf)
                    dx, dy, da = jit(p.key, nbeat(f), amp=7, ang=1.4)
                    dernier = max([b for b in beats if b <= f], default=a)
                    paste(img, p.rgba(i, z, p.focus), p.center[0] + dx, p.center[1] + dy, pop(f, dernier, n=3, amp=0.04) or 1.0, p.angle + da)
                else:
                    dx, dy, da = jit(p.key, nbeat(f), amp=9, ang=1.8)
                    paste(img, p.rgba(i), p.center[0] + dx, p.center[1] + dy, pop(f, p.f0, n=5, amp=0.10), p.angle + da)
            if pl["type"] == "figure":
                sc = pl["echelle"][0] + (pl["echelle"][1] - pl["echelle"][0]) * u
                crop, m = remplis[i]; hh = (y1 - y0) * sc
                ccx = W / 2 + ((x1 - x0) / 2 * sc - (pl["cx"] - x0) * sc); ccy = H - hh / 2 - pl.get("leve", 0)
                bord = np.dstack([np.ones_like(crop) * hexc(BLANC), sticker(m, 8)])
                sd = bord.copy(); sd[..., :3] = 0; sd[..., 3] = cv2.GaussianBlur(bord[..., 3], (0, 0), 6) * 0.5
                echo = np.dstack([np.ones_like(crop) * hexc(NOIR if pl["fond"] == "rouge" else ROUGE), sticker(m, 4) * 0.96])
                ex, ey, _ = (0, 0, 0) if apres else jit((pl["id"], "echo"), nbeat(f), amp=10, ang=0)
                paste(img, sd, ccx + 14, ccy + 10, sc); paste(img, echo, ccx - 34 + ex, ccy - 18 + ey, sc * 1.015)
                paste(img, bord, ccx, ccy, sc); paste(img, np.dstack([nb(crop, 0.85, 1.25), m]), ccx, ccy, sc)
            if pl["type"] == "carton":
                z = 1.0 + 0.035 * u
                paste(img, carton(), W / 2, H / 2 - 120, z, -1.5)
                for j, (tx, ty, ta) in enumerate(((190, 500, -32), (890, 500, 30), (190, 1180, 28), (890, 1180, -30))):
                    paste(img, SCOTCH_CARTON[j], W / 2 + (tx - W / 2) * z, H / 2 + (ty - H / 2) * z, 1.0, ta)
                for k, (im, cx, cy) in enumerate(gros_texte(pl["lignes"], 540)):
                    s = pop(f, a + fr(k * 0.45))
                    if s is not None: paste(img, im, W / 2 + (cx - W / 2) * z, H / 2 + (cy - H / 2) * z, s * z)
            for j, (im, cx, cy, t) in enumerate(txt):
                s = pop(f, fr(t))
                if s is not None:
                    dx, dy, da = jit((pl["id"], j), nbeat(f), amp=4, ang=1.0)
                    paste(img, im, cx + dx, cy + dy, s, da)
            if a == self.DROPF and i < 3: img = img + (1 - img) * [1.0, 0.6, 0.25][i]   # flash de 3 images au drop
            frames.append(finir(img, f))
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:4} {n:3} im  ({pl['type']}{', contrôle découpe ' + str(pl['_controle']) if '_controle' in pl else ''})")


if __name__ == "__main__":
    socle.lancer(Ransom, sys.argv[1:], __doc__)
