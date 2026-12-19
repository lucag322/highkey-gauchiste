#!/usr/bin/env python3
"""Générateur du style « pictogramme N&B + mots pochoir » : un edit = un fichier edit.json.

Recette (fiche inspis/2026-12-12 b3n1319 - pictogramme pochoir.md, réf @b3n1319 « Andy Burnham Speech Edit ») : fond NOIR pur ;
un pictogramme blanc géométrique dessiné par code (PIL), centré dans le haut (26 % de la hauteur, y 0,135-0,40) ; dessous, des
mots en Impact étiré à la verticale (x 1,4) coupé d'une fente de pochoir, blancs, mots-clés en rouge (#E4002B), empilés en
cartons (1 à 3 lignes) qui changent au rythme de la voix ; chaque mot entre en 4 images de bavure horizontale (lignes décalées,
comme la réf) puis reste net. Voix de la figure en direct dès 0 s, musique filtrée qui s'ouvre vers le drop. Le pictogramme se
remplace sur les temps forts (dissolution en blocs, pop, croix tamponnées). Au drop : flash blanc de 3 images, le pictogramme
éclate en blocs, un autre se recompose, rafale de cartons (extraits de la phrase, dans l'ordre, une fois chacun) calés sur les
frappes, puis un plan de la figure (N&B contrasté, grain, punch-in sur les frappes), fondu au noir. 18 s max, drop à 5 s max.
Variante validée (N1, Mélenchon) : pas de 2e animation après le drop : plans « plan » en synchro (la voix continue, mots NOUVEAUX en cartons
sur voile sombre, picto qui éclate sur la figure avec flash), plans de la figure, carton final « lignes » posé sur le dernier plan.
Source avec logo du décor : sources.X.logo [x0,y0,x1,y1] (1920×1080) est effacé (inpaint) avant le cadrage.

Usage : python pochoir.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=txt,rafale]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, out/apercu-<id>.mp4 (540×960),
plan-<id>.json, son.json, planche.jpg. HD : hd.py <id> <lotN> puis finir_hd.sh. Exemple complet : exemples/pochoir-N1.json.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  mots écrits comme à l'écran (majuscules, sans ponctuation, « 2 500 » = un mot) ;
  rouge [i…] : mots-clés rouges (1 à 3 mots) ;
  plans, chacun : id, type, fin, pourquoi ; trois types :
    « pochoir » (avant le drop, fin « drop ») : textes [{mots: [i0, i1], lignes [nb de mots par ligne…]}] : cartons de la phrase, mot
        à mot ; un mot outil (EN, UNE, C'EST, PAR, ONT…) entre avec le mot qui le suit (jamais seul à l'écran) ;
        picto [{nom, de, entree, sortie}] : pictogrammes (ecole, cadenas, calendrier) ; « de » : temps (s), « mot:i » (temps du
        mot i) ou « drop » ; entree : pop (défaut) | cut | assemble ; sortie {effet: dissout | eclate | cut, de, n} ; « croix » :
        [temps…] (calendrier : une case barrée à chaque temps) ;
    « rafale » (du drop à la dernière frappe) : picto (comme ci-dessus), power [{mots: [i0, i1], lignes, a}] : cartons posés sur
        les frappes (« a » : temps en s, calé sur la frappe), extraits de la phrase dans l'ordre, une fois chacun ;
    « plan » (la figure ; le dernier est « libre »: true) : src, t (temps source ou « synchro »), visage [x,y], vh, zoom, haut, punch [temps…],
        zone ; au moins mi-poitrine, tête entière (framing.py) ; facultatif : textes (cartons sur la figure), picto + flash (drop),
        lignes [« JEAN-LUC MÉLENCHON », « 2027 »] + y + lignes_t (carton final, dernière ligne rouge).
  Refuse : > 15 s, drop après 5 s, pictogramme ou carton hors zone sûre TikTok (x 0,17-0,83 ; y 0,12-0,75), 0 ou plus de 3 mots
  rouges, mot outil seul sur un carton, extraits dans le désordre ou répétés, premier plan qui n'est pas pictogramme + mots.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools, subprocess
import socle
from socle import Edit, Erreur, W, H, FPS, fr, write_mov, crop_916, HG, FF
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from fx import ease_out
from motspower import nb          # N&B contrasté + grain (et réglages framing d'aura.py : tête entière)

IMPACT = "/System/Library/Fonts/Supplemental/Impact.ttf"
ROUGE = (0xE4, 0x00, 0x2B)
SY = 1.4                          # étirement vertical d'Impact : condensé pochoir (réf : lettres 2,6 fois plus hautes que larges)
MAXW = 640                        # bloc de mots <= 60 % de la largeur (la boîte lue par Vision dépasse l'encre d'environ 3 %)
CAP_MAX = 300                     # hauteur de capitale max (15,6 % de H, comme la réf : 15,4 %)
Y_TXT = int(0.44 * H)             # haut des mots (sous le pictogramme)
PIC_H, PIC_TOP = 500, int(0.135 * H)
FONDU = 14                        # images de fondu au noir à la fin
OUTIL = {"EN", "UNE", "UN", "C'EST", "PAR", "ONT", "DE", "DU", "DES", "LE", "LA", "LES", "ET", "À", "AU", "AUX", "QUI", "QUE", "SUR", "POUR", "EST"}
BLOC_H = int(0.75 * H) - Y_TXT - 30   # hauteur max d'un carton (du haut des mots au bas de la zone sûre)
ZONE_X, ZONE_Y = (0.18 * W, 0.82 * W), (0.12 * H, 0.75 * H)


# ---------------- pictogrammes (blanc sur noir, dessinés en 640×560 puis ramenés à PIC_H) ----------------
def _canvas(): im = Image.new("L", (1280, 1120), 0); return im, ImageDraw.Draw(im)
def _fin(im): return np.asarray(im.resize((640, 560), Image.LANCZOS)).astype(np.float32) / 255

def _s(*a): return [2 * v for v in a]

@functools.lru_cache(None)
def picto_ecole():
    im, d = _canvas()
    d.rectangle(_s(316, 0, 324, 74), fill=255); d.polygon(_s(324, 4, 388, 22, 324, 42), fill=255)          # mât + drapeau
    d.polygon(_s(40, 244, 320, 70, 600, 244), fill=255)                                                    # fronton
    d.ellipse(_s(284, 146, 356, 218), fill=0); d.rectangle(_s(316, 160, 324, 186), fill=255); d.rectangle(_s(320, 180, 344, 188), fill=255)  # horloge
    d.rectangle(_s(30, 252, 610, 282), fill=255)                                                           # corniche
    d.rectangle(_s(60, 290, 580, 458), fill=255)                                                           # corps
    for x in (95, 185, 395, 485): d.rectangle(_s(x, 318, x + 60, 408), fill=0)                             # fenêtres
    d.ellipse(_s(280, 326, 360, 392), fill=0); d.rectangle(_s(280, 360, 360, 458), fill=0)                 # porte
    d.rectangle(_s(40, 466, 600, 494), fill=255); d.rectangle(_s(10, 502, 630, 532), fill=255)             # marches
    return _fin(im)

@functools.lru_cache(None)
def picto_cadenas():
    im, d = _canvas()
    d.ellipse(_s(170, 24, 470, 330), fill=255); d.ellipse(_s(232, 86, 408, 268), fill=0)                   # anse
    d.rounded_rectangle(_s(100, 232, 540, 540), radius=2 * 40, fill=255)                                   # corps
    d.ellipse(_s(276, 322, 364, 410), fill=0); d.polygon(_s(298, 392, 342, 392, 356, 480, 284, 480), fill=0)  # trou de serrure
    return _fin(im)

@functools.lru_cache(None)
def picto_calendrier(croix=0):
    """Calendrier 4×3 ; « croix » cases barrées (de gauche à droite, ligne par ligne)."""
    im, d = _canvas()
    d.rounded_rectangle(_s(50, 70, 590, 540), radius=2 * 30, fill=255)                                      # feuille
    d.rectangle(_s(100, 20, 136, 112), fill=255); d.rectangle(_s(504, 20, 540, 112), fill=255)             # anneaux
    d.rectangle(_s(86, 10, 150, 14), fill=0)
    k = 0
    for r in range(3):
        for c in range(4):
            x0, y0 = 94 + c * 116, 196 + r * 100; d.rectangle(_s(x0, y0, x0 + 92, y0 + 82), fill=0)
            if k < croix:
                d.line(_s(x0 + 14, y0 + 12, x0 + 78, y0 + 70), fill=255, width=2 * 12); d.line(_s(x0 + 78, y0 + 12, x0 + 14, y0 + 70), fill=255, width=2 * 12)
            k += 1
    return _fin(im)

@functools.lru_cache(None)
def picto_globe():
    im, d = _canvas()
    d.ellipse(_s(70, 60, 570, 560 - 0), fill=255)
    for box in ((190, 60, 450, 560), (250, 60, 390, 560)): d.ellipse(_s(*box), outline=0, width=2 * 14)       # méridiens
    d.line(_s(320, 60, 320, 560), fill=0, width=2 * 14)
    d.rectangle(_s(70, 296, 570, 324), fill=0)                                                              # équateur
    d.rectangle(_s(100, 170, 540, 190), fill=0); d.rectangle(_s(100, 430, 540, 450), fill=0)                 # parallèles
    d.ellipse(_s(70, 60, 570, 560), outline=255, width=2 * 14)
    return _fin(im)

@functools.lru_cache(None)
def picto_sablier():
    im, d = _canvas()
    d.rectangle(_s(120, 20, 520, 58), fill=255); d.rectangle(_s(120, 502, 520, 540), fill=255)
    d.polygon(_s(150, 70, 490, 70, 340, 280, 300, 280), fill=255); d.polygon(_s(300, 280, 340, 280, 490, 490, 150, 490), fill=255)
    d.polygon(_s(220, 100, 420, 100, 320, 214), fill=0); d.polygon(_s(240, 490, 400, 490, 320, 380), fill=0)     # sable
    d.rectangle(_s(314, 214, 326, 380), fill=0)
    return _fin(im)

@functools.lru_cache(None)
def picto_porte():
    im, d = _canvas()
    d.rectangle(_s(150, 30, 490, 540), fill=255); d.rectangle(_s(182, 62, 458, 540), fill=0)
    d.rectangle(_s(200, 80, 440, 540), fill=255)
    for y0, y1 in ((104, 250), (280, 460)): d.rectangle(_s(228, y0, 412, y1), fill=0)                         # panneaux
    d.ellipse(_s(392, 312, 424, 344), fill=0)
    return _fin(im)

@functools.lru_cache(None)
def picto_porte_ouverte():
    im, d = _canvas()
    d.rectangle(_s(150, 30, 490, 540), fill=255); d.rectangle(_s(182, 62, 458, 540), fill=0)                 # cadre, vide
    d.polygon(_s(182, 62, 300, 110, 300, 540, 182, 540), fill=255)                                           # battant ouvert
    d.rectangle(_s(212, 150, 270, 280), fill=0)
    d.ellipse(_s(330, 170, 430, 270), fill=255)                                                              # soleil
    d.polygon(_s(300, 540, 458, 540, 458, 440, 330, 400), fill=255)                                          # lumière au sol
    return _fin(im)

PICTOS = {"ecole": picto_ecole, "cadenas": picto_cadenas, "globe": picto_globe, "sablier": picto_sablier, "porte": picto_porte,
          "porte_ouverte": picto_porte_ouverte}

def masque_picto(nom, croix=0):
    """Masque alpha du pictogramme à sa taille d'écran (PIC_H de haut)."""
    if nom not in PICTOS and nom != "calendrier": raise Erreur(f"pictogramme inconnu : {nom} ({', '.join(sorted(PICTOS) + ['calendrier'])})")
    m = PICTOS[nom]() if nom in PICTOS else picto_calendrier(croix)
    return cv2.resize(m, (int(round(640 * PIC_H / 560)), PIC_H), interpolation=cv2.INTER_AREA)

def poser_masque(img, m, couleur=1.0, dx=0, dy=0, dest=None):
    """Pose un masque (alpha) blanc sur img, centré en x, haut à PIC_TOP, décalé de (dx, dy)."""
    h, w = m.shape; x0 = (W - w) // 2 + int(dx); y0 = PIC_TOP + int(dy)
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xb <= xa or yb <= ya: return
    a = m[ya - y0:yb - y0, xa - x0:xb - x0, None]
    img[ya:yb, xa:xb] = img[ya:yb, xa:xb] * (1 - a) + couleur * a


# ---------------- effets du pictogramme ----------------
@functools.lru_cache(None)
def blocs(nom, croix, taille):
    """Blocs non vides du pictogramme : (x, y, masque du bloc, vitesse dx, dy) ; vitesses fixes (graine par bloc)."""
    m = masque_picto(nom, croix); h, w = m.shape; rng = np.random.default_rng(7); out = []
    cx, cy = w / 2, h / 2
    for y in range(0, h, taille):
        for x in range(0, w, taille):
            b = m[y:y + taille, x:x + taille]
            if b.max() < 0.05: continue
            ang = np.arctan2(y + taille / 2 - cy, x + taille / 2 - cx) + rng.normal(0, 0.45)
            v = rng.uniform(14, 46)
            out.append((x, y, b.copy(), v * np.cos(ang), v * np.sin(ang) - 8))
    return out

def dessiner_blocs(img, nom, croix, k, n, sens):
    """k-ième image (0..n) d'un éclatement (sens +1) ou d'une recomposition (sens -1) des blocs, retombée en alpha."""
    m = masque_picto(nom, croix); h, w = m.shape; pad = 700
    layer = np.zeros((h + 2 * pad, w + 2 * pad), np.float32)
    u = k / n if sens > 0 else 1 - k / n                                     # 0 = en place, 1 = dispersé
    for x, y, b, vx, vy in blocs(nom, croix, 22):
        d = (u ** 1.3) * 14; ox, oy = int(x + vx * d), int(y + vy * d + 22 * d * u * 0.4)
        bh, bw = b.shape; X, Y = ox + pad, oy + pad
        if X < 0 or Y < 0 or X + bw > layer.shape[1] or Y + bh > layer.shape[0]: continue
        layer[Y:Y + bh, X:X + bw] = np.maximum(layer[Y:Y + bh, X:X + bw], b * (1 - u * 0.85))
    x0, y0 = (W - w) // 2 - pad, PIC_TOP - pad
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + layer.shape[1]), min(H, y0 + layer.shape[0])
    a = layer[ya - y0:yb - y0, xa - x0:xb - x0, None]
    img[ya:yb, xa:xb] = img[ya:yb, xa:xb] * (1 - a) + a

@functools.lru_cache(None)
def seuils(nom, croix):
    """Seuil de dissolution par bloc de 14 px : le haut part d'abord, avec du hasard."""
    m = masque_picto(nom, croix); h, w = m.shape; rng = np.random.default_rng(3)
    g = rng.random((h // 14 + 1, w // 14 + 1)).astype(np.float32); yy = (np.arange(h // 14 + 1) / (h / 14))[:, None]
    g = 0.6 * g + 0.4 * (1 - yy) * 1.0
    return np.kron(g, np.ones((14, 14), np.float32))[:h, :w]

def pop_scale(k, n=4, amp=0.14): return 1 + amp * (1 - min(1.0, k / n)) ** 2

def mettre_echelle(m, s):
    if abs(s - 1) < 1e-3: return m
    h, w = m.shape; M = cv2.getRotationMatrix2D((w / 2, h / 2), 0, s)
    return cv2.warpAffine(m, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)


# ---------------- mots pochoir ----------------
@functools.lru_cache(None)
def police(px): return ImageFont.truetype(IMPACT, int(px))

@functools.lru_cache(None)
def cap_ratio(): f = police(200); b = f.getbbox("H"); return (b[3] - b[1]) / 200

def taille_carte(lignes, bloc_h=None):
    """Corps d'Impact commun aux lignes d'un carton : tient dans MAXW, CAP_MAX et la hauteur du bloc (BLOC_H, ou bloc_h)."""
    n = len(lignes); s = min(MAXW / police(100).getlength(l) * 100 for l in lignes)
    cap_n = (bloc_h or BLOC_H) / (n + 0.16 * (n - 1))
    return int(min(s, min(CAP_MAX, cap_n) / (cap_ratio() * SY)))

@functools.lru_cache(None)
def calque_mot(mot, s):
    """Masque d'un mot (Impact corps s, étiré × SY, fente de pochoir), et son décalage (haut du masque par rapport à la ligne de base)."""
    f = police(s); asc, desc = f.getmetrics(); pad = int(s * 0.12); w = int(f.getlength(mot)) + 2 * pad
    im = Image.new("L", (w, asc + desc + 2 * pad), 0); ImageDraw.Draw(im).text((pad, pad + asc), mot, font=f, fill=255, anchor="ls")
    a = np.asarray(im).astype(np.float32) / 255
    a = cv2.resize(a, (w, int(round(a.shape[0] * SY))), interpolation=cv2.INTER_CUBIC)
    cap = cap_ratio() * s * SY; base = (pad + asc) * SY
    ys = int(base - cap * 0.50); ye = ys + max(5, int(cap * 0.045)); a[ys:ye] = 0                      # fente de pochoir à mi-hauteur
    return np.clip(a, 0, 1), pad, base

def disposer(lignes, rouges, y_top=None):
    """Place un carton : liste de mots {mot, x, y (ligne de base), s, rouge, i_ligne} ; y_top : haut des mots (défaut Y_TXT)."""
    y_top = y_top or Y_TXT
    s = taille_carte([" ".join(w for w, _ in l) for l in lignes], int(0.75 * H) - y_top - 30); f = police(s); cap = cap_ratio() * s * SY; gap = cap * 0.16
    mots = []; y = y_top + cap
    for li, l in enumerate(lignes):
        x0 = (W - f.getlength(" ".join(w for w, _ in l))) / 2
        for k, (w, idx) in enumerate(l):
            pre = " ".join(v for v, _ in l[:k]); xx = x0 + (f.getlength(pre + " ") if pre else 0)
            mots.append(dict(mot=w, x=xx, y=y, s=s, rouge=idx in rouges, idx=idx, ligne=li))
        y += cap + gap
    return mots

def bbox_mots(mots):
    xs0, ys0, xs1, ys1 = [], [], [], []
    for m in mots:
        a, pad, base = calque_mot(m["mot"], m["s"]); ys, xs = np.where(a > 0.3)
        xs0.append(m["x"] - pad + xs.min()); xs1.append(m["x"] - pad + xs.max()); ys0.append(m["y"] - base + ys.min()); ys1.append(m["y"] - base + ys.max())
    return min(xs0), min(ys0), max(xs1), max(ys1)

def glitch(a, k, cle):
    """Entrée comme la réf : lignes décalées horizontalement sur 4 images (44, 26, 12, 0 px)."""
    amp = (44, 26, 12, 0)[min(k, 3)]
    if not amp: return a
    rng = np.random.default_rng(abs(hash((cle, k))) % (2 ** 32)); out = a.copy()
    for y in range(0, a.shape[0], 9): out[y:y + 9] = np.roll(a[y:y + 9], int(rng.integers(-amp, amp + 1)), axis=1)
    return out

def poser_mot(img, m, k):
    a, pad, base = calque_mot(m["mot"], m["s"]); a = glitch(a, k, m["mot"] + str(m["idx"]))
    x0 = int(round(m["x"] - pad)); y0 = int(round(m["y"] - base)); h, w = a.shape
    xa, ya, xb, yb = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if xb <= xa or yb <= ya: return
    al = a[ya - y0:yb - y0, xa - x0:xb - x0, None]
    c = np.array(ROUGE[::-1], np.float32) / 255 if m["rouge"] else np.ones(3, np.float32)               # BGR
    img[ya:yb, xa:xb] = img[ya:yb, xa:xb] * (1 - al) + c * al


# ---------------- l'edit ----------------
class Pochoir(Edit):
    STYLE = "Pictogramme pochoir"
    MAX_S = 18.0
    SOUS_VOIX_DB = -11
    DEBUT_DB = -11
    PASSE_BAS_HZ = 600
    FONDU_S = 0.45

    def images(self, cle, t, n, vitesse=100):
        """Comme Edit.images (vitesse 100 seulement) mais en lecture paresseuse : une image float32 à la fois (un plan de figure de
        100 images ne tient pas en float32 sous 2,5 Go)."""
        if vitesse < 100: raise Erreur("pochoir.py : pas de ralenti")
        s = self.sources(cle); ech = "scale=1920:1080:flags=lanczos:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2"
        ts = [t + i / FPS for i in range(n)]; need = [int(round((x - t) * s["fps"])) for x in ts]
        p = subprocess.run([FF, "-v", "error", "-ss", "%.4f" % t, "-i", str(HG / s["fichier"]), "-frames:v", str(max(need) + 1),
                            "-vf", ech, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True)
        a = np.frombuffer(p.stdout, np.uint8).reshape(-1, 1080, 1920, 3)
        if not len(a): raise Erreur(f"source {cle} illisible à {t:.2f} s")
        class Paresseux:
            def __len__(self): return len(need)
            def __getitem__(self, i):
                fr_ = a[min(need[i], len(a) - 1)]
                if s.get("logo"):                                   # logo du décor (« L'UNION POPULAIRE ») effacé : zone [x0,y0,x1,y1] en 1920×1080
                    x0, y0, x1, y1 = s["logo"]; fr_ = fr_.copy(); roi = np.ascontiguousarray(fr_[y0:y1, x0:x1])
                    m = np.zeros(roi.shape[:2], np.uint8); m[:] = 255
                    fr_[y0:y1, x0:x1] = cv2.inpaint(roi, m, 7, cv2.INPAINT_TELEA)
                return fr_.astype(np.float32) / 255
        return Paresseux()

    def t_de(self, x):
        """Temps (s, timeline) d'une valeur d'edit.json : nombre, « drop » ou « mot:i »."""
        if x == "drop": return self.DROP
        if isinstance(x, str) and x.startswith("mot:"): return self.mots[int(x[4:])][1]
        return float(x)

    def cartes_de(self, pl, cle):
        """Cartons d'un plan : [{lignes (mots disposés), t0, t1, revele {idx: temps}}]."""
        rouges = set(self.e.get("rouge", [])); cartes = []
        for b in pl.get(cle, []):
            i0, i1 = b["mots"]; k = i0; lignes = []
            for nb_ in b.get("lignes", [i1 - i0]): lignes.append([(self.e["mots"][j][0], j) for j in range(k, k + nb_)]); k += nb_
            if k != i1: raise Erreur(f"{pl['id']} : « lignes » {b.get('lignes')} ne font pas les {i1 - i0} mots de {b['mots']}")
            revele = {}
            for j in range(i1 - 1, i0 - 1, -1):                       # un mot outil entre avec le mot qui le suit (si celui-ci n'est pas un mot outil)
                mot = self.e["mots"][j][0]
                revele[j] = revele[j + 1] if mot in OUTIL and j + 1 < i1 and self.e["mots"][j + 1][0] not in OUTIL else self.mots[j][1]
            if cle == "power": revele = {j: self.t_de(b["a"]) for j in range(i0, i1)}
            cartes.append(dict(lignes=disposer(lignes, rouges, b.get("y") and int(b["y"] * H)), mots=b["mots"], t0=min(revele.values()), revele=revele, brut=lignes))
        for c, d in zip(cartes, cartes[1:]): c["t1"] = d["t0"]
        if cartes: cartes[-1]["t1"] = pl["a"] / FPS + pl["n"] / FPS
        return cartes

    def verifier_style(self):
        e = self.e; plans = e["plans"]
        if self.DROP > 5.0: raise Erreur(f"drop à {self.DROP:.2f} s : 5 s au plus (règles rétention)")
        types = [pl["type"] for pl in plans]
        if types[0] != "pochoir": raise Erreur("le premier plan est « pochoir » (pictogramme + mots, pas d'image)")
        if types[-1] != "plan": raise Erreur("le dernier plan montre la figure (type « plan », libre)")
        if "rafale" in types and not all(t == "plan" for t in types[types.index("rafale") + 1:]): raise Erreur("après la rafale : des plans de la figure seulement")
        if not 1 <= len(e.get("rouge", [])) <= 3: raise Erreur("1 à 3 mots rouges")
        self.pochoir = {}; self.finale = {}
        for pl in plans:
            if pl["type"] not in ("pochoir", "rafale", "plan"): raise Erreur(f"{pl['id']} : type pochoir | rafale | plan")
            if pl["type"] == "plan" and not pl.get("visage"): raise Erreur(f"{pl['id']} : visage [x,y] pour cadrer la tête entière")
            cle = {"pochoir": "textes", "rafale": "power", "plan": "textes"}[pl["type"]]
            ca = self.cartes_de(pl, cle); self.pochoir[pl["id"]] = ca
            if not ca and pl["type"] != "plan": raise Erreur(f"{pl['id']} : aucun carton")
            for c in ca:
                if all(m["mot"] in OUTIL for m in c["lignes"]): raise Erreur(f"{pl['id']} : carton « {' '.join(m['mot'] for m in c['lignes'])} » : que des mots outils")
                self.zone_ok(pl["id"], c["lignes"])
            if pl.get("lignes"):                                    # carton final posé sur le plan (nom, 2027…) : une ligne par mot, la dernière en rouge
                mots = [w for l in pl["lignes"] for w in l.split()]
                self.finale[pl["id"]] = disposer([[(w, 1000 + k)] for k, w in enumerate(mots)], {1000 + len(mots) - 1}, int(pl.get("y", 0.44) * H))
                self.zone_ok(pl["id"], self.finale[pl["id"]])
        if PIC_TOP < ZONE_Y[0] or PIC_TOP + PIC_H > ZONE_Y[1]: raise Erreur("pictogramme hors zone sûre")
        dern = -1
        for c in self.pochoir[[p["id"] for p in plans if p["type"] == "rafale"][0]] if "rafale" in types else []:
            if c["mots"][0] < dern: raise Erreur("rafale : extraits dans le désordre ou répétés")
            dern = c["mots"][1]

    def zone_ok(self, pid, mots):
        x0, y0, x1, y1 = bbox_mots(mots)
        if x0 < ZONE_X[0] or x1 > ZONE_X[1] or y0 < ZONE_Y[0] or y1 > ZONE_Y[1]:
            raise Erreur(f"{pid} : carton « {' '.join(m['mot'] for m in mots)} » hors zone sûre TikTok (x {x0 / W:.2f}-{x1 / W:.2f}, y {y0 / H:.2f}-{y1 / H:.2f})")

    # ---- rendu d'un plan « pochoir » ou « rafale » ----
    def etat_picto(self, pl, t, f):
        """Dessine les pictogrammes du plan à l'instant t (s) ; f = image du plan."""
        img = self._img
        for it in pl.get("picto", []):
            de = self.t_de(it["de"]); nom = it["nom"]; entree = it.get("entree", "pop"); so = it.get("sortie")
            croix = sum(1 for c in it.get("croix", []) if t >= c)
            fi = fr(t) - fr(de)                                          # images depuis l'entrée
            if fi < 0: continue
            if so:
                fs = fr(t) - fr(self.t_de(so["de"])); n = so.get("n", 12)
                if fs >= n and so["effet"] != "cut": continue
                if fs >= 0 and so["effet"] == "cut": continue
                if fs >= 0 and so["effet"] == "dissout":
                    m = masque_picto(nom, croix); p = ease_out(fs / n) * 1.0; a = (seuils(nom, croix) > p * 1.02).astype(np.float32); poser_masque(img, m * a); continue
                if fs >= 0 and so["effet"] == "eclate": dessiner_blocs(img, nom, croix, fs, n, +1); continue
            if entree == "assemble":
                n = it.get("n", 8)
                if fi < n: dessiner_blocs(img, nom, croix, fi, n, -1); continue
            m = masque_picto(nom, croix)
            if entree == "pop": m = mettre_echelle(m, pop_scale(fi))
            poser_masque(img, m)

    def rendre(self, pl):
        if pl["type"] == "plan": return self.rendre_figure(pl)
        cartes = self.pochoir[pl["id"]]; n = pl["n"]; a0 = pl["a"]; dernier = pl is self.e["plans"][-1]

        def frames():
            for f in range(n):
                t = (a0 + f) / FPS; self._img = np.zeros((H, W, 3), np.float32)
                self.etat_picto(pl, t, f)
                c = next((c for c in cartes if c["t0"] - 1e-6 <= t < c["t1"] - 1e-6), None)
                if c:
                    for m in c["lignes"]:
                        tr = c["revele"][m["idx"]]
                        if t >= tr - 1e-6: poser_mot(self._img, m, fr(t) - fr(tr))
                if pl["type"] == "rafale" and f < 3: v = (0.95, 0.55, 0.20)[f]; self._img = self._img * (1 - v) + v
                yield self._img
        write_mov(frames(), self.out / pl["clip"])
        print(f"  {pl['id']} : {n} images (pochoir)")

    def rendre_figure(self, pl):
        """La figure : N&B contrasté + grain, punch-in sur les frappes ; au drop (« flash ») flash blanc 3 images et pictogramme qui éclate
        par-dessus ; cartons de la phrase mot à mot (voile sombre derrière) ; carton final « lignes » ; fondu au noir si dernier plan."""
        raw, views = self.cadrer(pl); n = pl["n"]; a0 = pl["a"]; cartes = self.pochoir.get(pl["id"], []); fin = self.finale.get(pl["id"])
        dernier = pl is self.e["plans"][-1]
        yy = np.arange(H, dtype=np.float32)[:, None, None] / H
        bande = np.clip((yy - 0.36) / 0.10, 0, 1) * np.clip((0.82 - yy) / 0.06, 0, 1)             # voile sombre y 0,36-0,82

        def frames():
            for f in range(n):
                t = (a0 + f) / FPS; cx, cy, vh = views[f]
                g = nb(crop_916(raw[f], cx, cy, vh), np.random.default_rng(1000 + f), 0.93)
                c = next((c for c in cartes if c["t0"] - 1e-6 <= t < c["t1"] - 1e-6), None)
                if c or fin:
                    u = min(1.0, (f + 1) / 6) if c is None else 1.0
                    g = g * (1 - 0.55 * bande * (u if fin else 1.0))
                if pl.get("picto"): self._img = g; self.etat_picto(pl, t, f); g = self._img
                if c:
                    for m in c["lignes"]:
                        tr = c["revele"][m["idx"]]
                        if t >= tr - 1e-6: poser_mot(g, m, fr(t) - fr(tr))
                if fin:
                    for k, m in enumerate(fin):
                        tr = pl.get("lignes_t", 0.35) + k * 0.12
                        if f / FPS >= tr: poser_mot(g, m, int(round((f / FPS - tr) * FPS)))
                if pl.get("flash") and f < 3: v = (0.95, 0.55, 0.20)[f]; g = g * (1 - v) + v
                k = n - 1 - f
                if k < FONDU and dernier: g = g * (k / FONDU)
                yield g
        write_mov(frames(), self.out / pl["clip"])
        print(f"  {pl['id']} : {n} images (figure)")

    VOIX_APRES_DROP = 4.0        # la phrase continue sur le drop (la voix reste audible : musique baissée sous elle)
    DUCK_DB = -8                 # musique sous la voix après le drop

    def courbe_musique(self, t, vfin, fin):
        """Musique : sous la voix avant le drop, pleine sur le coup du drop (0,2 s), puis baissée tant que la voix parle, pleine après."""
        if vfin <= self.DROP + 0.2: return np.interp(t, [0, 0.2, vfin - 0.2, self.DROP - 0.03, self.DROP, fin], [self.DEBUT_DB, self.SOUS_VOIX_DB, self.SOUS_VOIX_DB, -10, 0, 0])
        return np.interp(t, [0, 0.25, self.DROP - 0.03, self.DROP, self.DROP + 0.2, vfin - 0.1, vfin + 0.35, fin],
                         [self.DEBUT_DB, self.SOUS_VOIX_DB, self.SOUS_VOIX_DB + 3, 0, self.DUCK_DB, self.DUCK_DB, 0, 0])

    def apercu(self):
        """Comme Edit.apercu, mais dans out/ (preview/ n'est pas touché) ; contrôle par verif_apercu.sh via un lien preview/apercu-<id>.mp4."""
        plan = __import__("json").loads((self.d / f"plan-{self.id}.json").read_text()); ins, fl = [], []
        for i, v in enumerate(plan["video"]):
            ins += ["-i", v["path"]]; fl.append(f"[{i}:v]trim=start_frame={v['s']}:end_frame={v['e']},setpts=PTS-STARTPTS,scale=540:960,setsar=1[v{i}]")
        k = len(plan["video"]); fl.append("".join(f"[v{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0[v]")
        sortie = self.out / f"apercu-{self.id}.mp4"
        subprocess.run([FF, "-v", "error", "-y", *ins, "-i", plan["audio"][0]["path"], "-filter_complex", ";".join(fl), "-map", "[v]", "-map", f"{k}:a",
                        "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "192k", "-shortest", str(sortie)], check=True)
        print("aperçu", sortie)
        lien = HG / f"preview/apercu-{self.id}.mp4"
        if lien.is_symlink() or lien.exists(): lien.unlink()
        lien.symlink_to(sortie)
        try: subprocess.run(["bash", str(socle.OUTILS / "verif_apercu.sh"), self.id, str(self.d / "planche.jpg")])
        finally: lien.unlink()


if __name__ == "__main__":
    socle.lancer(Pochoir, sys.argv[1:], __doc__)
