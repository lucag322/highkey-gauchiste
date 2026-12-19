#!/usr/bin/env python3
"""Générateur du style « dessin au trait + scrapbook papier » (réf. @spliinx, edit Gabriel Attal, fiche inspis/2026-12-12 spliinx) :
un edit = un fichier edit.json, même principe que ransom.py. Ne modifie ni socle.py ni les autres générateurs (sous-classe de Edit).

Recette (mesurée sur la réf) : papier blanc cassé #F5F2EB, la figure tracée au stylo bleu #1F3FBF (contour XDoG de l'image détourée, trait
légèrement tremblé, visage vidé sauf les lunettes), gros titre serif Didot qui se tape mot à mot quand la figure le dit (mot-clé rouge souligné
au feutre), puis la figure « se remplit » : découpe collée (bord blanc de gazette, ombre) en N&B contrasté grainé, la vidéo vivante, le tracé
bleu qui dépasse ; au drop, flash puis fond gris anthracite texturé, titre serif crème, photos N&B scotchées (carrées ou polaroïd, vidéo vivante,
qui claquent sur les frappes), cercle rouge tracé à la main, coin de cadre bleu, annotations manuscrites ; carton final « JEAN-LUC MÉLENCHON »
+ « 2027 » sur papier clair avec la figure collée.

Usage : python dessin.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=A,B1]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
        (ce venv a été déplacé le 12/11 dans ~/.claude/_desactive-2026-11-12/skills/resolve-studio-editor/.venv ; le script relance verif_apercu avec lui).
Sorties : comme ransom.py (out/<id>_<plan>.mov ProRes 1080×1920, out/<id>-mix.wav, plan-<id>.json, son.json, preview/apercu-<id>.mp4 + planche).

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  son.frappes : frappes mesurées (timeline, s) ; les coupes et les poses de photos tombent dessus ;
  plans, chacun : type (dessin | scrap | carton), fin (comme socle : « drop », frappe visée, ou « libre »: true pour le dernier plan) ;
    dessin (avant le drop, un seul plan) : src (source de la voix), t_dessin (temps source de l'image dessinée), t_live (temps source où la
      découpe vivante prend le relais, synchro de la voix), centre [x,y] (px canvas où tombe le visage), echelle (1 = 1 px source = 1 px),
      point [x,y] (0-1 dans l'image : poitrine, pour la découpe), trace_s (durée du tracé), textes [{mots: [i0,i1], lignes: [[i0,i1],…],
      rouge: [i…] (mots rouges soulignés), taille, y}] (sous-titres : chaque mot se tape quand la figure le dit, un bloc remplace le précédent) ;
    scrap (après le drop) : fond (anthracite), titre {lignes: ["…"], rouge: [indice de ligne soulignée], t, taille, y},
      photos [{src, t (temps source), cadre [x0,y0,x1,y1] en 1920×1080, largeur (px), centre [fx,fy] (canvas 0-1), angle (°), entree (s dans le plan),
      forme (carre | polaroid), legende (polaroid), cercle [u,v,rx,ry] (0-1 dans la photo), coins ["hg","bd"], pousse (zoom lent 1 → pousse)}],
      notes [{txt, pos [fx,fy], angle, t}] (annotations manuscrites crème), punch [temps dans le plan] ;
    carton : lignes ["JEAN-LUC MÉLENCHON" → deux lignes], millesime "2027", src/t/cadre/point (découpe vivante de la figure), centre, echelle.
  Photos : jamais de visage qui sorte de la zone sûre TikTok (x 0,17-0,83, y 0,12-0,75) : contrôlé par zones_tiktok.py à la fin.
"""
import sys, os, json, subprocess, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import socle
from socle import Edit, Erreur, W, H, FPS, fr, hexc, rgb, skey, paste, write_mov, HG, FF
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from decoupe import masques as decoupe_masques, controle, bas_dechire

PYVENV = os.path.expanduser("~/.claude/_desactive-2026-11-12/skills/resolve-studio-editor/.venv/bin/python")
PAPIER, ANTHRACITE, CREME, ENCRE = "#F5F2EB", "#1C1D1E", "#F5EEE2", "#1A1A1A"
BLEU, ROUGE, BLANC = "#1F3FBF", "#C8161D", "#F8F6F0"
XMIN, XMAX, YMIN, YMAX = 0.17 * W, 0.83 * W, 0.12 * H, 0.75 * H
S = "/System/Library/Fonts/Supplemental/"
SERIF = (S + "Didot.ttc", 0); SERIF_B = (S + "Didot.ttc", 2)
MAIN = (S + "Bradley Hand Bold.ttf", 0); FEUTRE = ("/System/Library/Fonts/MarkerFelt.ttc", 1)
_fc = {}
def font(spec, size):
    if (spec, int(size)) not in _fc: _fc[spec, int(size)] = ImageFont.truetype(spec[0], int(size), index=spec[1])
    return _fc[spec, int(size)]
def smooth(u): u = float(np.clip(u, 0, 1)); return u * u * (3 - 2 * u)


# ---------------- fonds papier ----------------
def fond_papier(clair=True, seed=3):
    """Papier blanc cassé (clair) ou gris anthracite froissé : bruit basse fréquence + grain + fibres + plis, éclairé en relief."""
    rng = np.random.default_rng(seed)
    base = hexc(PAPIER if clair else ANTHRACITE)
    mott = cv2.resize(rng.normal(0, 1, (20, 12)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
    grain = cv2.GaussianBlur(rng.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 0.9)
    froisse = cv2.GaussianBlur(rng.normal(0, 1, (H // 4, W // 4)).astype(np.float32), (0, 0), 5)
    froisse = cv2.resize(froisse, (W, H), interpolation=cv2.INTER_CUBIC)
    gx, gy = cv2.Sobel(froisse, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(froisse, cv2.CV_32F, 0, 1, ksize=3)
    relief = (gx * 0.7 + gy * 0.7); relief /= (np.abs(relief).max() + 1e-6)
    fib = np.zeros((H, W), np.float32)
    for _ in range(260):
        x, y = rng.integers(0, W), rng.integers(0, H); a = rng.uniform(0, 6.28); l = rng.uniform(8, 38)
        cv2.line(fib, (x, y), (int(x + l * math.cos(a)), int(y + l * math.sin(a))), float(rng.choice([-1, 1])) * rng.uniform(0.3, 1), 1)
    k = 0.0065 if clair else 0.030
    img = base * (1 + k * mott[..., None] + k * 0.6 * grain[..., None] + (0.020 if clair else 0.045) * relief[..., None] + 0.012 * fib[..., None])
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    vig = 1 - 0.10 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) * 0.5
    return np.clip(img * vig[..., None], 0, 1).astype(np.float32)


# ---------------- tracés à la main ----------------
def champs(seed, n=3, amp=2.4):
    """n champs de déplacement basse fréquence (tremblé du stylo, change toutes les 3 images)."""
    rng = np.random.default_rng(seed); out = []
    for _ in range(n):
        out.append(tuple(cv2.resize(rng.normal(0, 1, (30, 17)).astype(np.float32) * amp, (W, H), interpolation=cv2.INTER_CUBIC) for _ in range(2)))
    return out

def trembler(pts, fld):
    xi = np.clip(pts[:, 0].astype(int), 0, W - 1); yi = np.clip(pts[:, 1].astype(int), 0, H - 1)
    return pts + np.stack([fld[0][yi, xi], fld[1][yi, xi]], 1)

def trait(alpha, pts, p, ep, fld=None):
    """Dessine sur alpha (uint8) le début (fraction p) de la polyligne pts, épaisseur ep."""
    k = int(round(np.clip(p, 0, 1) * (len(pts) - 1))) + 1
    if k < 2: return
    q = pts[:k]
    if fld is not None: q = trembler(q, fld)
    cv2.polylines(alpha, [np.round(q).astype(np.int32).reshape(-1, 1, 2)], False, 255, ep, cv2.LINE_AA)

def pts_cercle(cx, cy, rx, ry, seed, tours=1.14):
    rng = np.random.default_rng(seed); a0 = rng.uniform(-2.6, -2.0); n = 90
    a = a0 + np.linspace(0, 2 * math.pi * tours, n)
    r = 1 + 0.05 * np.sin(a * 2 + rng.uniform(0, 6)) + np.linspace(0.0, 0.09, n)       # la boucle se ferme à côté du départ
    return np.stack([cx + rx * r * np.cos(a), cy + ry * r * np.sin(a)], 1).astype(np.float32)

def pts_souligne(x0, x1, y, seed):
    rng = np.random.default_rng(seed); n = 40; t = np.linspace(0, 1, n)
    return np.stack([x0 + (x1 - x0) * t, y + 5 * np.sin(t * 5 + rng.uniform(0, 3)) - 6 * t + rng.normal(0, 0.8, n)], 1).astype(np.float32)

def pts_coin(x, y, sx, sy, L=95):
    """Coin de cadre (L) : sommet (x, y), branches vers x+sx*L et y+sy*L."""
    t = np.linspace(0, 1, 14)
    a = np.stack([x + sx * L * t[::-1], np.full(14, y)], 1); b = np.stack([np.full(14, x), y + sy * L * t], 1)
    return np.concatenate([a, b[1:]]).astype(np.float32)

def colorer(img, alpha_u8, couleur, op=1.0):
    a = (cv2.GaussianBlur(alpha_u8, (0, 0), 0.6).astype(np.float32) / 255 * op)[..., None]
    img *= (1 - a); img += hexc(couleur) * a


# ---------------- textes ----------------
class Texte:
    """Blocs de texte serif tapés mot à mot : mots = [(texte, ligne, image_de_départ, rouge, souligné)], une pose par ligne."""
    def __init__(self, mots, spec, taille, y0, pas, couleur, largeur_max=640, centre=W / 2):
        self.mots, self.spec, self.couleur = mots, spec, couleur
        lignes = {}
        for i, m in enumerate(mots): lignes.setdefault(m[1], []).append(i)
        taille = int(taille)
        while True:                                   # une ligne ne dépasse jamais 66 % de la largeur (zone sûre)
            f = font(spec, taille); lw = [f.getlength(" ".join(mots[i][0] for i in ix)) for ix in lignes.values()]
            if max(lw) <= largeur_max or taille < 40: break
            taille -= 3
        self.f = f; self.taille = taille; self.pos = {}; self.base = {}
        for (L, ix), w in zip(lignes.items(), lw):
            x = centre - w / 2; y = y0 + L * pas * taille
            for i in ix:
                self.pos[i] = x; self.base[i] = y + taille * 0.8
                x += f.getlength(mots[i][0] + " ")
        self.pas = pas

    def masques(self, f, ep=10, ts=None):
        """(masque encre, masque rouge, masque soulignés) à l'image f."""
        m0, m1 = Image.new("L", (W, H), 0), Image.new("L", (W, H), 0)
        d0, d1 = ImageDraw.Draw(m0), ImageDraw.Draw(m1); sou = np.zeros((H, W), np.uint8)
        for i, (txt, L, f0, rouge, souligne) in enumerate(self.mots):
            if f < f0: continue
            n = len(txt); duree = max(3, int(n * 0.55)); k = min(n, 1 + int((f - f0) * n / duree)) if f - f0 < duree else n
            (d1 if rouge else d0).text((self.pos[i], self.base[i]), txt[:k], font=self.f, fill=255, anchor="ls")
            if souligne and f - f0 >= duree:
                w = self.f.getlength(txt); p = (f - f0 - duree) / 7
                trait(sou, pts_souligne(self.pos[i] - 4, self.pos[i] + w + 6, self.base[i] + 20, skey(txt)), p, ep)
        return np.array(m0), np.array(m1), sou


# ---------------- photos / découpes ----------------
def lire_video(chemin, t, n, crop, size):
    """n images à 30 i/s depuis t (s) de la source : crop (x0,y0,x1,y1) puis scale (w,h) ; uint8 BGR (n,h,w,3)."""
    x0, y0, x1, y1 = crop; w, h = size
    vf = f"fps={FPS},crop={x1 - x0}:{y1 - y0}:{x0}:{y0},scale={w}:{h}:flags=lanczos"
    p = subprocess.run([FF, "-v", "error", "-ss", "%.4f" % t, "-i", str(chemin), "-vf", vf, "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True)
    a = np.frombuffer(p.stdout, np.uint8)
    k = len(a) // (w * h * 3)
    if k == 0: raise Erreur(f"source illisible à {t:.2f} s : {chemin}")
    a = a[:k * w * h * 3].reshape(k, h, w, 3)
    return np.concatenate([a, np.repeat(a[-1:], n - k, 0)]) if k < n else a

def noir_blanc(img, tint=True, grain=0.03, seed=0):
    """N&B contrasté adouci, ombres encre et hautes lumières crème, grain ; img float 0-1 BGR."""
    g = img[..., 0] * 0.114 + img[..., 1] * 0.587 + img[..., 2] * 0.299
    g = np.clip((g - 0.05) / 0.88, 0, 1); g = 0.55 * g + 0.45 * (g * g * (3 - 2 * g))
    rng = np.random.default_rng(seed); g = np.clip(g + rng.normal(0, grain, g.shape).astype(np.float32), 0, 1)
    lo, hi = np.array([0.075, 0.07, 0.07], np.float32), np.array([0.90, 0.93, 0.955], np.float32)
    return g[..., None] * (hi - lo) + lo

def demi_teinte(img, grain_png):
    """Look gazette de la réf : contraste dur + pointillé, quasi binaire (encre #111 / papier)."""
    g = img[..., 0] * 0.114 + img[..., 1] * 0.587 + img[..., 2] * 0.299
    g = np.clip((g - 0.10) / 0.72, 0, 1)
    v = np.clip(g + 0.19 * grain_png, 0, 1)
    b = np.clip((v - 0.36) / 0.26, 0, 1); b = b * b * (3 - 2 * b)
    lo, hi = np.array([0.06, 0.06, 0.07], np.float32), np.array([0.90, 0.93, 0.96], np.float32)
    return b[..., None] * (hi - lo) + lo

def alpha_papier(m, rng_seed, ep_bord=14, dechire=3.0):
    """Découpe en papier : masque m (float 0-1) -> (alpha du bord blanc, alpha de la figure), bord irrégulier."""
    d = cv2.distanceTransform((m < 0.5).astype(np.uint8), cv2.DIST_L2, 5)
    bruit = cv2.GaussianBlur(np.random.default_rng(rng_seed).normal(0, 1, m.shape).astype(np.float32), (0, 0), 4) * dechire * 2.5
    bord = np.clip(ep_bord + bruit - d + 1, 0, 1) * np.clip(d - 0 + 1, 0, 1)
    bord = np.clip(ep_bord + bruit - d, 0, 1)
    return bord, np.clip(m, 0, 1)

def poser_decoupe(dst, fig_bgr, m, fond_clair, seed, reveal=None):
    """Colle sur dst la figure (float BGR pleine image du canvas) de masque m : ombre, bord blanc de gazette, figure."""
    bord, fig = alpha_papier(m, seed)
    if reveal is not None: bord, fig = bord * reveal, fig * reveal
    ombre = cv2.GaussianBlur(np.roll(np.roll(bord, 9, 0), 5, 1), (0, 0), 9) * (0.32 if fond_clair else 0.7)
    dst *= (1 - ombre[..., None])
    a = bord[..., None]; dst[:] = dst * (1 - a) + hexc(BLANC) * a
    a = fig[..., None]; dst[:] = dst * (1 - a) + fig_bgr * a



# ---------------- vectorisation du trait ----------------
def amincir(b):
    """Zhang-Suen : squelette d'1 pixel d'une carte binaire (uint8 0/1)."""
    img = (b > 0).astype(np.int16); changed = True
    while changed:
        changed = False
        for step in (0, 1):
            p = np.pad(img, 1)
            P2, P3, P4, P5 = p[:-2, 1:-1], p[:-2, 2:], p[1:-1, 2:], p[2:, 2:]
            P6, P7, P8, P9 = p[2:, 1:-1], p[2:, :-2], p[1:-1, :-2], p[:-2, :-2]
            B = P2 + P3 + P4 + P5 + P6 + P7 + P8 + P9
            seq = [P2, P3, P4, P5, P6, P7, P8, P9, P2]
            A = sum(((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.int16) for i in range(8))
            c = (img == 1) & (B >= 2) & (B <= 6) & (A == 1)
            c &= ((P2 * P4 * P6 == 0) & (P4 * P6 * P8 == 0)) if step == 0 else ((P2 * P4 * P8 == 0) & (P2 * P6 * P8 == 0))
            if c.any(): img[c] = 0; changed = True
    return img.astype(np.uint8)

def chainer(sk):
    """Chaîne les pixels du squelette en traits ordonnés : on part des extrémités, on continue tout droit aux carrefours."""
    ys, xs = np.nonzero(sk); pix = set(zip(xs.tolist(), ys.tolist()))
    D = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)]
    def voisins(p): return [(p[0] + dx, p[1] + dy) for dx, dy in D if (p[0] + dx, p[1] + dy) in pix]
    deg = {p: len(voisins(p)) for p in pix}
    starts = sorted([p for p in pix if deg[p] == 1], key=lambda p: (p[1], p[0])) + sorted(pix, key=lambda p: (p[1], p[0]))
    vus = set(); out = []
    for s0 in starts:
        if s0 in vus: continue
        path = [s0]; vus.add(s0); cur = s0; d = None
        while True:
            cand = [q for q in voisins(cur) if q not in vus]
            if not cand: break
            if d is None: q = cand[0]
            else: q = max(cand, key=lambda q: (q[0] - cur[0]) * d[0] + (q[1] - cur[1]) * d[1])
            d = (q[0] - cur[0], q[1] - cur[1]); path.append(q); vus.add(q); cur = q
            for r in voisins(cur): pass
        if len(path) >= 12: out.append(np.array(path, np.float32))
    return out

def longueur(p): return float(np.sum(np.hypot(*np.diff(p, axis=0).T))) if len(p) > 1 else 0.0

def lisser(p, k, pas):
    """Moyenne glissante (bords tenus), puis rééchantillonnage à pas constant : trait propre et régulier."""
    if len(p) < 3: return p
    k = min(k, len(p) // 2 * 2 - 1) if len(p) > 4 else 1
    if k > 1:
        pad = np.concatenate([np.repeat(p[:1], k // 2, 0), p, np.repeat(p[-1:], k // 2, 0)])
        ker = np.ones(k) / k
        p = np.stack([np.convolve(pad[:, 0], ker, "valid"), np.convolve(pad[:, 1], ker, "valid")], 1).astype(np.float32)
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    if s[-1] < pas * 2: return p
    t = np.arange(0, s[-1], pas); t = np.append(t, s[-1])
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], 1).astype(np.float32)



class Plume:
    """Un seul stylo qui trace les traits l'un après l'autre à vitesse régulière (un peu ralentie aux virages), la pointe visible.
    Tremblé très léger et CONSTANT : le déplacement d'un point ne dépend que de son trait et de sa position, jamais de l'image."""
    def __init__(self, traits, sc, ox, oy, T, pause=0, avance=3):
        self.p = []
        for k, (c, w) in enumerate(traits):
            q = c * sc + np.array([ox, oy], np.float32); q = q.astype(np.float64)
            s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(q, axis=0).T))])
            ph = np.random.default_rng(100 + k).uniform(0, 6.28, 4)
            q = q + np.stack([1.1 * np.sin(s / 29 + ph[0]) + 0.6 * np.sin(s / 11 + ph[1]), 1.1 * np.sin(s / 37 + ph[2]) + 0.6 * np.sin(s / 13 + ph[3])], 1)
            d = np.diff(q, axis=0); ang = np.arctan2(d[:, 1], d[:, 0]); turn = np.abs(np.angle(np.exp(1j * np.diff(ang, prepend=ang[0]))))
            turn = np.convolve(turn, np.ones(5) / 5, "same")
            cw = np.concatenate([[0], np.cumsum(np.hypot(d[:, 0], d[:, 1]) * (1 + 2.5 * turn))])
            self.p.append({"q": q.astype(np.float32), "cw": cw, "ep": max(3, int(round(6 * w)))})
        self.total = sum(x["cw"][-1] for x in self.p)
        # intérieur : vitesse fixe (120 px/image) mais jamais moins de 1,5 image par trait ; le contour extérieur prend le temps qui reste
        dint = [max(1.5, x["cw"][-1] / 120.0) for x in self.p[1:]]
        reste = T + avance - sum(dint) - pause * (len(self.p) - 1)
        reste = max(reste, 14.0); self.v = self.p[0]["cw"][-1] / reste; t = -float(avance)
        self.vit = [self.v] + [x["cw"][-1] / d for x, d in zip(self.p[1:], dint)]
        for x, vk in zip(self.p, self.vit): x["f0"] = t; x["v"] = vk; x["f1"] = t + x["cw"][-1] / vk; t = x["f1"] + pause
        self.fait = np.zeros((H, W), np.uint8); self.n = 0

    def image(self, f):
        """(encre uint8, position de la pointe ou None) à l'image f ; à appeler dans l'ordre des images."""
        while self.n < len(self.p) and self.p[self.n]["f1"] <= f:
            x = self.p[self.n]; cv2.polylines(self.fait, [np.round(x["q"]).astype(np.int32).reshape(-1, 1, 2)], False, 255, x["ep"], cv2.LINE_AA); self.n += 1
        if self.n >= len(self.p): return self.fait, None
        x = self.p[self.n]; al = self.fait.copy()
        if f < x["f0"]: return al, (self.p[self.n - 1]["q"][-1] if self.n else x["q"][0])
        u = (f - x["f0"]) * x["v"]; k = int(np.searchsorted(x["cw"], u))
        k = max(1, min(k, len(x["q"]) - 1)); q = x["q"][:k + 1]
        cv2.polylines(al, [np.round(q).astype(np.int32).reshape(-1, 1, 2)], False, 255, x["ep"], cv2.LINE_AA)
        return al, q[-1]

class Dessin(Edit):
    STYLE = "Dessin au trait + scrapbook papier"
    MAX_S = 15.0
    PASSE_BAS = False

    # ---------- règles du style ----------
    def verifier_style(self):
        pl = self.e["plans"]
        if pl[0]["type"] != "dessin": raise Erreur("le premier plan est « dessin » (figure tracée dès 0,0 s)")
        if pl[-1]["type"] != "carton": raise Erreur("le dernier plan est « carton » (nom + figure)")
        if self.DROP > 5.0: raise Erreur(f"drop à {self.DROP:.2f} s : 5 s au plus (règles rétention)")
        if self.FIN / FPS > 14.5: raise Erreur("14,5 s au plus pour l'aperçu")
        if self.e["voix"]["a"] > 0.05: raise Erreur("la voix démarre dès 0 s")
        for p in pl:
            if p["type"] == "scrap":
                for ph in p["photos"]:
                    if ph["largeur"] > 0.66 * W * 1.35: raise Erreur(f"photo {p['id']} trop large pour la zone sûre")

    # ---------- plan A : dessin ----------
    def rendre(self, pl):
        out = self.out / pl["clip"]
        {"dessin": self.rendre_dessin, "scrap": self.rendre_scrap, "carton": self.rendre_carton}[pl["type"]](pl, out)
        print(f"  {pl['id']} : {pl['n']} images -> {out.name}")

    def placement(self, pl, face):
        """(échelle, ox, oy) : source -> canvas, le visage tombe en pl['centre']."""
        s = pl.get("echelle", 1.0); cx, cy = pl["centre"]
        fcx, fcy = face[0] + face[2] / 2, face[1] + face[3] / 2
        return s, cx - fcx * s, cy - fcy * s

    def visage(self, cle, t, fps):
        import framing
        framing.CACHE = str(self.cache / "visages"); chemin = str(HG / self.sources(cle)["fichier"])
        fl = framing.detect(chemin, int(round(t * fps)), 1, fps)[0]
        if not fl: raise Erreur(f"aucun visage à {t:.2f} s dans {cle}")
        return max(fl, key=lambda f: f[3])

    def masques_figure(self, cle, t, n, pt, nom, crop=None):
        """Découpes de la personne (decoupe.py) pour n images à partir de t ; images uint8 BGR pleine source."""
        s = self.sources(cle); box = (0, 0, 1920, 1080)
        lecture = lire_video(HG / s["fichier"], t, n, box, (1920, 1080))
        ms = decoupe_masques([lecture[i] for i in range(n)], box, pt, str(self.cache / nom))
        return lecture, ms

    def lignes(self, still, m, face):
        """Tracé du dessinateur, calculé UNE fois sur l'image fixe (still) : contour extérieur en un trait continu (tête, épaules ; le
        bord du cadre n'est jamais tracé), puis éléments intérieurs (cheveux, sourcils, lunettes, nez, bouche, col, cravate, plis) en
        traits fins, du haut vers le bas. Vectorisé (XDoG -> amincissement Zhang-Suen -> chaînage -> lissage -> rééchantillonnage) ;
        renvoie [(polyligne px source, épaisseur relative)] dans l'ordre du dessin."""
        g = cv2.cvtColor(still, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
        mb = (m > 0.5).astype(np.uint8)
        fx, fy, fw, fh = face
        def xdog(sig):
            a = cv2.GaussianBlur(g, (0, 0), sig); b = cv2.GaussianBlur(g, (0, 0), sig * 1.6); d = 31 * a - 30 * b
            return np.where(d >= 0, 1.0, 1 + np.tanh(10 * d)) < 0.5
        fin, gros = xdog(1.3), xdog(1.45)
        zone = np.zeros(g.shape, bool)                                    # visage et cheveux : échelle plus grosse (traits qui font la ressemblance)
        zone[int(fy - 0.6 * fh):int(fy + 1.2 * fh), int(fx - 0.35 * fw):int(fx + 1.35 * fw)] = True
        L = np.where(zone, gros, fin)
        bande = np.zeros(g.shape, bool)                                   # cheveux et lunettes : échelle fine (mèches, montures)
        bande[int(fy - 0.5 * fh):int(fy + 0.02 * fh), int(fx - 0.1 * fw):int(fx + 1.15 * fw)] = True
        bande[int(fy + 0.12 * fh):int(fy + 0.5 * fh), int(fx - 0.2 * fw):int(fx + 1.2 * fw)] = True
        L = np.where(bande, xdog(1.05), L)
        dist_in = cv2.distanceTransform(mb, cv2.DIST_L2, 5)               # distance au bord du sujet
        L &= dist_in > 12                                                 # rien sur le bord (déjà tracé) ni hors du sujet
        L = cv2.morphologyEx(L.astype(np.uint8), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        n, lab, st, _ = cv2.connectedComponentsWithStats(L, 8)
        for j in range(1, n):
            if st[j, cv2.CC_STAT_AREA] < 70: L[lab == j] = 0              # petits bouts parasites
        ys, xs = np.nonzero(L); y0, y1, x0, x1 = ys.min() - 2, ys.max() + 3, xs.min() - 2, xs.max() + 3
        sk = amincir(L[y0:y1, x0:x1])
        inter = [p + np.array([x0, y0], np.float32) for p in chainer(sk) if len(p) >= 12]
        inter = [lisser(p, 9, 4.0) for p in inter]
        inter = [p for p in inter if longueur(p) >= 38]
        # contour extérieur : le plus long trait du contour du masque sans le bord du cadre
        cs, _ = cv2.findContours(mb, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        c = max(cs, key=len)[:, 0, :].astype(np.float32)
        h_, w_ = mb.shape; bord = (c[:, 0] <= 2) | (c[:, 0] >= w_ - 3) | (c[:, 1] >= h_ - 3) | (c[:, 1] <= 2)
        if bord.any():
            k = int(np.argmax(bord)); c = np.roll(c, -k, 0); bord = np.roll(bord, -k)
            runs, cur = [], []
            for pt, bd in zip(c, bord):
                if bd:
                    if len(cur) > 20: runs.append(np.array(cur))
                    cur = []
                else: cur.append(pt)
            if len(cur) > 20: runs.append(np.array(cur))
            c = max(runs, key=len)
        outer = lisser(c.astype(np.float32), 15, 5.0)
        if outer[0, 1] > outer[-1, 1]: pass                               # départ où il part (côté gauche ou droit) : le tracé suit le contour
        # intérieur : par bandes de 90 px de haut en bas, de gauche à droite ; chaque trait commence par son extrémité haute
        rangees = []
        for p in inter:
            if p[0, 1] > p[-1, 1]: p = p[::-1]
            rangees.append(p)
        rangees.sort(key=lambda p: (int(p[:, 1].min() // 90), float(p[:, 0].min())))
        # dessin épuré : les traits du visage et des cheveux d'abord (ils font la ressemblance), puis quelques lignes longues du col et de la cravate ;
        # on retire les petits plis du costume ; au plus ~1700 px de traits intérieurs pour que la plume reste lisible
        def dans_zone(p): return zone[int(np.clip(p[:, 1].mean(), 0, g.shape[0] - 1)), int(np.clip(p[:, 0].mean(), 0, g.shape[1] - 1))]
        vis = sorted([p for p in rangees if dans_zone(p) and longueur(p) >= 40], key=longueur, reverse=True)[:14]
        corps = sorted([p for p in rangees if not dans_zone(p) and longueur(p) >= 150], key=longueur, reverse=True)[:2]
        keep = {id(p) for p in vis + corps}
        rangees = [p for p in rangees if id(p) in keep]
        return [(outer, 1.0)] + [(p, 0.78) for p in rangees]

    def rendre_dessin(self, pl, out):
        n = pl["n"]; s = self.sources(pl["src"]); sfps = s["fps"]
        papier = fond_papier(True, 3)
        face = self.visage(pl["src"], pl["t_dessin"], sfps)
        sc, ox, oy = self.placement(pl, face)
        # --- tracé : image dessinée + masque ---
        still = lire_video(HG / s["fichier"], pl["t_dessin"], 1, (0, 0, 1920, 1080), (1920, 1080))[0]
        mstill = decoupe_masques([still], (0, 0, 1920, 1080), pl["point"], str(self.cache / "seg_still"))[0]
        plume = Plume(self.lignes(still, mstill, face), sc, ox, oy, fr(pl["t_live_tl"]) - 3)
        print(f"  {pl['id']} : {len(plume.p)} traits ({plume.total:.0f} px, plume {plume.v:.0f} px/image), visage {face[0]:.0f},{face[1]:.0f} {face[2]:.0f}x{face[3]:.0f}")
        flds = champs(11)
        # --- découpe vivante (collée) ---
        f_live = fr(pl["t_live_tl"]); nl = n - f_live
        lecture, ms = self.masques_figure(pl["src"], pl["t_live"], nl, pl["point"], "seg_live")
        rng_g = np.random.default_rng(5)
        grain = cv2.GaussianBlur(rng_g.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 1.1); grain /= (grain.std() * 2.6)
        # --- textes ---
        blocs = []
        for b in pl["textes"]:
            mots = []
            for L, (i0, i1) in enumerate(b["lignes"]):
                for i in range(i0, i1):
                    mots.append((self.e["mots"][i][0].upper(), L, fr(self.mots[i][1]), i in b.get("rouge", []), i in b.get("souligne", b.get("rouge", []))))
            blocs.append(Texte(mots, SERIF, b.get("taille", 118), b.get("y", 236), 1.02, ENCRE))
        debuts = [fr(self.mots[b["mots"][0]][1]) for b in pl["textes"]]
        M = np.float32([[sc, 0, ox], [0, sc, oy]])
        def frames():
            for f in range(n):
                img = papier.copy()
                # tracé bleu : un seul stylo, pointe visible
                al, pointe = plume.image(f)
                colorer(img, al, BLEU, 0.93)
                if pointe is not None: cv2.circle(img, (int(pointe[0]), int(pointe[1])), 7, hexc("#0A1C66").tolist(), -1, cv2.LINE_AA)
                # découpe vivante
                if f >= f_live:
                    i = f - f_live; fig = cv2.warpAffine(lecture[i], M, (W, H), flags=cv2.INTER_AREA if sc < 1 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT)
                    mk = cv2.warpAffine(bas_dechire(ms[i], 4), M, (W, H), flags=cv2.INTER_LINEAR)
                    fig = demi_teinte(fig.astype(np.float32) / 255, grain)
                    u = (f - f_live) / 8; yy = np.arange(H, dtype=np.float32)[:, None]
                    seuil = (1 - smooth(u)) * (H + 200) - 100 + cv2.resize(np.random.default_rng(f).normal(0, 28, (1, 40)).astype(np.float32), (W, 1), interpolation=cv2.INTER_CUBIC)
                    reveal = (yy > seuil).astype(np.float32) if u < 1 else None
                    poser_decoupe(img, fig, mk, True, 9, reveal)
                # texte (bloc courant)
                k = max([j for j, d in enumerate(debuts) if f >= d] or [-1])
                if k >= 0:
                    m0, m1, sou = blocs[k].masques(f)
                    colorer(img, m0, ENCRE, 0.97); colorer(img, m1, ROUGE, 0.97); colorer(img, sou, ROUGE, 0.92)
                if f == n - 1 or True:
                    pass
                yield img
        write_mov(frames(), out)

    # ---------- plans B : scrapbook ----------
    def photo_template(self, ph, w, h):
        """RGBA de la photo (cadre blanc, légende polaroïd, scotch, ombre) et position/taille de la zone image."""
        forme = ph.get("forme", "carre"); b = 15 if forme == "carre" else 20; bas = 15 if forme == "carre" else 86
        pad = 46; TW, TH = w + 2 * b + 2 * pad, h + b + bas + 2 * pad
        a = np.zeros((TH, TW), np.float32)
        a[pad:pad + h + b + bas, pad:pad + w + 2 * b] = 1
        rng = np.random.default_rng(skey(ph["src"]) + int(ph["t"] * 10))
        bruit = cv2.GaussianBlur(rng.normal(0, 1, a.shape).astype(np.float32), (0, 0), 3)
        a = np.clip(cv2.GaussianBlur(a, (0, 0), 1.2) + bruit * (0.55 if forme == "carre" else 0.12) * (a > 0) * (a < 1), 0, 1)
        ombre = cv2.GaussianBlur(np.roll(np.roll(a, 14, 0), 9, 1), (0, 0), 11) * 0.62
        rgba = np.zeros((TH, TW, 4), np.float32)
        rgba[..., :3] = hexc(BLANC); rgba[..., 3] = np.maximum(a, ombre)
        sh = (ombre > a)[..., None]; rgba[..., :3] = np.where(sh, 0.0, rgba[..., :3])
        im = Image.new("RGBA", (TW, TH), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
        if ph.get("legende"):
            d.text((TW / 2, pad + h + b + bas * 0.62), ph["legende"], font=font(MAIN, 38), fill=(30, 30, 32, 255), anchor="mm")
        if forme == "polaroid":
            d.polygon([(TW / 2 - 70, pad - 14), (TW / 2 + 74, pad - 8), (TW / 2 + 70, pad + 30), (TW / 2 - 74, pad + 24)], fill=(235, 226, 205, 150))
        t = np.array(im).astype(np.float32) / 255
        al = t[..., 3:4]; rgba[..., :3] = rgba[..., :3] * (1 - al) + t[..., [2, 1, 0]] * al; rgba[..., 3] = np.maximum(rgba[..., 3], t[..., 3])
        return rgba, (pad + b, pad + b)

    def rendre_scrap(self, pl, out):
        n = pl["n"]; fond = fond_papier(False, 21 + skey(pl["id"]) % 7)
        titre = pl.get("titre"); T = None
        if titre:
            mots = []; f0 = fr(titre.get("t", 0.0))
            for L, ligne in enumerate(titre["lignes"]):
                for w in ligne.split(" "):
                    mots.append((w, L, f0 + len(mots) * 2, L in titre.get("rouge", []), L in titre.get("rouge", [])))
            T = Texte(mots, SERIF, titre.get("taille", 128), titre.get("y", 232), 1.04, CREME)
        # photos : lecture + gabarit
        el = []
        for j, ph in enumerate(pl["photos"]):
            s = self.sources(ph["src"]); x0, y0, x1, y1 = ph["cadre"]; w = int(ph["largeur"]); h = int(round(w * (y1 - y0) / (x1 - x0)))
            frames_ph = lire_video(HG / s["fichier"], ph["t"], n - fr(ph.get("entree", 0.0)), (x0, y0, x1, y1), (w, h))
            tpl, off = self.photo_template(ph, w, h)
            el.append((ph, frames_ph, tpl, off, w, h, noir_blanc))
        punch = [fr(t) for t in pl.get("punch", [])]
        flds = champs(31)
        def frames():
            for f in range(n):
                img = fond.copy()
                if T is not None:
                    m0, m1, sou = T.masques(f)
                    colorer(img, m0, CREME, 0.97); colorer(img, m1, CREME, 0.97); colorer(img, sou, ROUGE, 0.95)
                al_r = np.zeros((H, W), np.uint8); al_b = np.zeros((H, W), np.uint8)
                for j, (ph, fp, tpl, (ox_, oy_), w, h, _) in enumerate(el):
                    f0 = fr(ph.get("entree", 0.0))
                    if f < f0: continue
                    i = f - f0; u = i / 5
                    z = (1 + 0.16 * (1 - smooth(u)) ** 2) * (1 + ph.get("pousse", 0.03) * i / max(n, 1))
                    for p in punch:
                        if f >= p: z *= 1 + 0.05 * max(0.0, 1 - (f - p) / 5)
                    ang = ph.get("angle", 0) + 5 * (1 - smooth(u)) * (1 if j % 2 else -1)
                    t = tpl.copy(); pic = noir_blanc(fp[i].astype(np.float32) / 255, True, 0.03, i * 7 + j)
                    t[oy_:oy_ + h, ox_:ox_ + w, :3] = pic; t[oy_:oy_ + h, ox_:ox_ + w, 3] = 1
                    cx, cy = ph["centre"][0] * W, ph["centre"][1] * H
                    if i < 3: t[..., 3] *= (i + 1) / 4
                    paste(img, t, cx, cy, z, ang)
                    # annotations liées à la photo : cercle rouge, coins bleus (coordonnées photo -> canvas)
                    TH_, TW_ = t.shape[:2]; r = math.radians(ang)
                    def vers_canvas(u_, v_):
                        px, py = (ox_ + u_ * w) - TW_ / 2, (oy_ + v_ * h) - TH_ / 2
                        return (cx + z * (px * math.cos(r) - py * math.sin(r)), cy + z * (px * math.sin(r) + py * math.cos(r)))
                    if ph.get("cercle"):
                        u_, v_, rx, ry = ph["cercle"]; c = vers_canvas(u_, v_)
                        pts = pts_cercle(c[0], c[1], rx * w * z, ry * h * z, skey(ph["src"]))
                        trait(al_r, pts, (i - 8) / 9, 9, flds[(f // 3) % 3])
                    for k, cn in enumerate(ph.get("coins", [])):
                        sx, sy = (1 if cn[1] == "g" else -1), (1 if cn[0] == "h" else -1)
                        u_, v_ = (0 if cn[1] == "g" else 1), (0 if cn[0] == "h" else 1); c = vers_canvas(u_, v_)
                        trait(al_b, pts_coin(c[0] - sx * 26, c[1] - sy * 26, sx, sy), (i - 4 - 2 * k) / 6, 9, flds[(f // 3) % 3])
                colorer(img, al_b, BLEU, 0.95); colorer(img, al_r, ROUGE, 0.96)
                # notes manuscrites
                for nt in pl.get("notes", []):
                    k = f - fr(nt.get("t", 0.0))
                    if k < 0: continue
                    txt = nt["txt"][:max(1, int(len(nt["txt"]) * min(1, k / 9)))]
                    im = Image.new("L", (700, 90), 0); ImageDraw.Draw(im).text((350, 45), txt, font=font(MAIN, nt.get("taille", 40)), fill=255, anchor="mm")
                    cx, cy = nt["pos"][0] * W, nt["pos"][1] * H
                    M = cv2.getRotationMatrix2D((350, 45), nt.get("angle", 0), 1.0); M[0, 2] += cx - 350; M[1, 2] += cy - 45
                    colorer(img, cv2.warpAffine(np.array(im), M, (W, H)), CREME, 0.95)
                # flash au drop (début du premier plan scrap)
                if pl.get("flash") and f < 3:
                    a = (0.85, 0.5, 0.2)[f]; img = img * (1 - a) + hexc(PAPIER) * a
                yield img
        write_mov(frames(), out)

    # ---------- carton final ----------
    def rendre_carton(self, pl, out):
        n = pl["n"]; s = self.sources(pl["src"]); sfps = s["fps"]
        papier = fond_papier(True, 8)
        x0, y0, x1, y1 = (0, 0, 1920, 1080)
        lecture, ms = self.masques_figure(pl["src"], pl["t"], n, pl["point"], "seg_carton")
        face = self.visage(pl["src"], pl["t"] + 0.3, sfps)
        sc, ox, oy = self.placement(pl, face); M = np.float32([[sc, 0, ox], [0, sc, oy]])
        rng_g = np.random.default_rng(6)
        grain = cv2.GaussianBlur(rng_g.normal(0, 1, (H, W)).astype(np.float32), (0, 0), 1.1); grain /= (grain.std() * 2.6)
        prenom, nom = pl["lignes"][0].split(" ", 1); pl["millesime"] = pl["lignes"][1]
        mots = [(prenom, 0, 0, False, False), (nom, 1, 3, False, False)]
        T = Texte(mots, SERIF_B, pl.get("taille", 108), pl.get("y", 236), 1.04, ENCRE)
        fm = font(FEUTRE, 215); wm = fm.getlength(pl["millesime"]); ym = pl.get("y_millesime", 700); xm = W / 2 - wm / 2
        flds = champs(41); punch = [fr(t) for t in pl.get("punch", [])]
        fade = int(0.28 * FPS)
        def frames():
            for f in range(n):
                img = papier.copy()
                i = f; fig = cv2.warpAffine(lecture[i], M, (W, H), flags=cv2.INTER_CUBIC)
                mk = cv2.warpAffine(bas_dechire(ms[i], 4), M, (W, H), flags=cv2.INTER_LINEAR)
                u = min(1.0, f / 7); yy = np.arange(H, dtype=np.float32)[:, None]
                reveal = (yy > (1 - smooth(u)) * (H + 100) - 50).astype(np.float32) if u < 1 else None
                fig = demi_teinte(fig.astype(np.float32) / 255, grain)
                poser_decoupe(img, fig, mk, True, 13, reveal)
                m0, m1, sou = T.masques(f)
                colorer(img, m0, ENCRE, 0.97)
                # 2027 : feutre rouge, tapé puis souligné à la main
                k = f - 8
                if k >= 0:
                    t2 = Image.new("L", (W, H), 0); d = ImageDraw.Draw(t2)
                    z = 1.0
                    for p in punch:
                        if f >= p: z += 0.07 * max(0.0, 1 - (f - p) / 5)
                    ft = font(FEUTRE, 215 * z)
                    nn = max(1, min(len(pl["millesime"]), 1 + k // 2))
                    d.text((W / 2, ym + 120), pl["millesime"][:nn], font=ft, fill=255, anchor="mm") if nn < len(pl["millesime"]) else d.text((W / 2, ym + 120), pl["millesime"], font=ft, fill=255, anchor="mm")
                    colorer(img, np.array(t2), ROUGE, 0.97)
                    al = np.zeros((H, W), np.uint8)
                    trait(al, pts_souligne(xm - 10, xm + wm + 14, ym + 268, 5), (k - 10) / 8, 12, flds[(f // 3) % 3]); colorer(img, al, ROUGE, 0.95)
                # coin bleu
                al = np.zeros((H, W), np.uint8); fb = flds[(f // 3) % 3]
                trait(al, pts_coin(150, pl.get("y_coin", 905), 1, 1), (f - 14) / 6, 9, fb)
                trait(al, pts_coin(W - 150, pl.get("y_coin", 905) + 640, -1, -1), (f - 18) / 6, 9, fb); colorer(img, al, BLEU, 0.95)
                if f >= n - fade: img = img * (n - 1 - f) / fade
                yield img
        write_mov(frames(), out)

    def apercu(self):
        super().apercu()
        sortie = HG / f"preview/apercu-{self.id}.mp4"
        r = subprocess.run([PYVENV, str(HG / "_claude/outils/checkcut.py"), str(sortie)], capture_output=True, text=True)
        print("checkcut (venv déplacé) :", " ".join(l for l in (r.stdout + r.stderr).splitlines() if "tête" in l or l[:1].isdigit()) or "rien")


if __name__ == "__main__":
    socle.lancer(Dessin, sys.argv[1:], __doc__)
