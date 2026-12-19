#!/usr/bin/env python3
"""Générateur du style « typo géante + silhouettes rouges » : un edit = un fichier edit.json, comme les autres générateurs.

Recette tirée de la réf @ferlo.__ (TikTok 7715012447022697750, fiche « 2026-12-12 ferlo - typo géante silhouettes rouges ») :
  - cartons de mots immenses sur fond noir : sans-serif condensé blanc (Impact, initiale grande + petites capitales, carton
    incliné de quelques degrés, mots qui s'ajoutent un à un sur la voix, ~3,3 mots/s) et mots-clés en serif didone très
    étiré (Bodoni 72 Bold, rouge ou blanc), plein cadre et rognés par les bords : le mot géant est la signature ;
  - plans « silhouette » : vraie personne détourée (decoupe.py) en aplat sombre presque noir (#040404 + trace de relief)
    sur fond rouge plein (#AC0404), collée en bas du cadre, du texte par-dessus ; plusieurs silhouettes peuvent se superposer ;
  - coupes sèches, à la parole avant le drop (fin_mot) et sur les temps après ; flash court au drop ; fondu au noir de fin.
Une coupe = une idée ; les silhouettes apparaissent une fois, sur le mot qui les concerne (RN), fixes ou en poussée lente. Le premier plan montre du texte dès la 1re image. 15 s max.

Usage : python typogeante.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=P1,S2]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
        (ce venv a été déplacé le 12/12/2026 vers ~/.claude/_desactive-2026-11-12/skills/resolve-studio-editor/.venv/bin/python).
Sorties comme les autres générateurs : out/<id>_<plan>.mov, out/<id>-mix.wav, plan-<id>.json, son.json, preview/apercu-<id>.mp4.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  credit {lignes [texte, …], y, h} : petite ligne d'attribution (qui parle, où, quand) posée du début jusqu'au drop ;
  plans, chacun : id, type, fin | fin_mot, pourquoi, et selon le type :
    « mots » (fond noir) : blocs [bloc, …]
    « silhouette » (fond rouge) : figures [figure, …] (dans l'ordre, de l'arrière vers l'avant) et blocs [bloc, …] ; fond (hex,
      défaut #AC0404) ; punch (true : la silhouette rebondit de 3,5 % sur chaque temps ; défaut false : une silhouette qui bouge à chaque frappe n'a pas de sens, Luca 12/12) ; pousse_texte (zoom final des mots du plan, défaut 1,04)
  figure : src, t (temps source du 1er instant), pt [x, y] (un point sur la poitrine, normalisé dans la zone), zone [x0,y0,x1,y1]
      (sans bandeau ni logo, image 1920×1080 ; défaut : celle de la source), echelle (px canvas par px source), dx (décalage
      horizontal du centre, px), pousse (zoom final, défaut 1.04), ton (clarté du relief, défaut 0.10 ; 0 = aplat pur)
  bloc (texte) : mots [i0, i1] + lignes [nb de mots par ligne] (mots de la voix, chacun posé quand la figure le dit) OU
      lignes [texte, …] (texte libre, posé à t secondes après le début du plan, défaut 0) ;
      police « impact » | « didone » ; couleur « blanc » | « rouge » | « noir » ; y (centre, px sur 1920) ; w (largeur max, px) ;
      h (hauteur de ligne max, px) ; etire (didone : étirement vertical, défaut 2.0) ; angle (degrés) ; initiale (impact : grande
      initiale, défaut true) ; geant (true : le bloc peut dépasser les bords gauche et droit, d'au plus 6 % de la largeur de
      chaque côté, avec dx pour le décaler ; message complet lisible) ; t (secondes depuis le début du plan) ; pas (secondes entre
      deux lignes d'un bloc libre).
Refuse : > 15 s, premier plan sans texte à la 1re image, texte non géant hors zone sûre TikTok
(x 0,17-0,83 ; y 0,12-0,75), bloc géant qui dépasse de plus de 6 %, membre coupé sur une silhouette (decoupe.controle), plus les
règles communes du socle (phrase sur le drop, mots affichés une fois dans l'ordre…).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools
import socle
from socle import Edit, Erreur, W, H, FPS, fr, skey, write_mov, hexc
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from fx import ease_out
from decoupe import masques as decoupe_masques, controle, planche

F_IMPACT = "/System/Library/Fonts/Supplemental/Impact.ttf"
F_DIDONE = ("/System/Library/Fonts/Supplemental/Bodoni 72.ttc", 2)           # Bodoni 72 Bold
COULEURS = {"blanc": "#FCFCFC", "rouge": "#C41E2A", "noir": "#040404"}       # rouge des mots : le #AC242C de la réf, éclairci pour un téléphone
FOND_NOIR, FOND_ROUGE = "#040404", "#AC0404"                                 # mesurés sur la réf (images 0,3 s et 4,5 s)
PETITE = 0.74                                                                # petites capitales : 74 % de l'initiale
XMIN, XMAX, YMIN, YMAX = 0.17 * W, 0.83 * W, 0.12 * H, 0.75 * H              # zone sûre TikTok
ROGNE = 0.06                                                                 # un bloc géant dépasse d'au plus 6 % de chaque côté
FONDU = 10                                                                   # images de fondu au noir à la fin


# ---------------- texte ----------------
@functools.lru_cache(None)
def impact(size): return ImageFont.truetype(F_IMPACT, max(8, int(size)))
@functools.lru_cache(None)
def didone(size): return ImageFont.truetype(F_DIDONE[0], max(8, int(size)), index=F_DIDONE[1])

def larg_impact(txt, size, initiale=True):
    """Largeur (px) d'une ligne Impact : initiale de chaque mot à `size`, le reste en petites capitales."""
    w = 0.0
    for mot in txt.split(" "):
        for i, c in enumerate(mot):
            w += impact(size if (i == 0 or not initiale) else size * PETITE).getlength(c)
        w += size * 0.30
    return w - size * 0.30

def haut_impact(size): return impact(size).getbbox("H")[3] - impact(size).getbbox("H")[1]

def ligne_impact(mots, size, initiale=True):
    """Masque L (tight) d'une ligne Impact (liste de mots), initiales grandes, lettres sur la même ligne de base."""
    wtot = int(larg_impact(" ".join(mots), size, initiale)) + 8; hh = int(size * 1.4)
    im = Image.new("L", (wtot, hh), 0); d = ImageDraw.Draw(im); x = 2.0; base = int(size * 1.15)
    for mot in mots:
        for i, c in enumerate(mot):
            f = impact(size if (i == 0 or not initiale) else size * PETITE)
            d.text((x, base), c, font=f, fill=255, anchor="ls"); x += f.getlength(c)
        x += size * 0.30
    a = np.asarray(im); ys, xs = np.where(a > 0)
    if not len(ys): return np.zeros((1, 1), np.float32)
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.float32) / 255

@functools.lru_cache(None)
def ligne_didone(txt, w, hmax, etire):
    """Masque L d'une ligne Bodoni Bold ajustée à la largeur w et étirée en hauteur (jamais plus haute que hmax)."""
    f = didone(220); im = Image.new("L", (int(f.getlength(txt)) + 40, 420), 0); d = ImageDraw.Draw(im)
    d.text((20, 330), txt, font=f, fill=255, anchor="ls")
    a = np.asarray(im); ys, xs = np.where(a > 40); a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    hh = a.shape[0] * (w / a.shape[1]) * etire
    if hh > hmax: hh = hmax
    return cv2.resize(a, (int(w), int(hh)), interpolation=cv2.INTER_AREA).astype(np.float32) / 255

def poser(canvas, m, cx, cy):
    """Colle le masque m centré en (cx, cy) dans canvas (H×W), rognage aux bords."""
    h, w = m.shape; x0, y0 = int(round(cx - w / 2)), int(round(cy - h / 2))
    X0, Y0, X1, Y1 = max(0, x0), max(0, y0), min(W, x0 + w), min(H, y0 + h)
    if X1 > X0 and Y1 > Y0: canvas[Y0:Y1, X0:X1] = np.maximum(canvas[Y0:Y1, X0:X1], m[Y0 - y0:Y1 - y0, X0 - x0:X1 - x0])


# ---------------- l'edit ----------------
class TypoGeante(Edit):
    STYLE = "Typo géante + silhouettes rouges"
    MAX_S = 15.0
    TEMPS_MIN = 0.7                                                        # un plan dure au moins ~0,4 s (une parole peut faire changer de carton plus vite qu’un temps)
    SOUS_VOIX_DB = -15
    DEBUT_DB = -20
    PASSE_BAS_HZ = 380
    FONDU_S = 0.35

    def decouper(self):
        for pl in self.e["plans"]:                                                # les blocs de mots de la voix tiennent lieu de « textes » (contrôle du socle)
            pl["textes"] = [{"mots": b["mots"]} for b in pl.get("blocs", []) if "mots" in b]
        super().decouper()

    # ----- mise en page d'un bloc : lignes (texte, états visibles), taille, positions -----
    def mise_en_page(self, b):
        if id(b) not in self._mep: self._mep[id(b)] = (b, self._mise_en_page(b))      # b gardé : son id ne sert pas deux fois
        return self._mep[id(b)][1]

    def _mise_en_page(self, b):
        """Calcule les lignes du bloc : [{txt, mots [(mot, temps)], w, h, y}] ; temps None = posé au début du bloc."""
        police = b.get("police", "impact"); wmax = b.get("w", 640); hmax = b.get("h", 240)
        if "mots" in b:
            i0, i1 = b["mots"]; k = i0; lignes = []
            for nbm in b.get("lignes", [i1 - i0]):
                lignes.append([(self.mots[j][0].rstrip(".,"), self.mots[j][1]) for j in range(k, k + nbm)]); k += nbm      # ponctuation finale non affichée
        else:
            pas = b.get("pas", 0.0); lignes = [[(t, b.get("t", 0.0) + i * pas)] for i, t in enumerate(b["lignes"])]
        out = []
        if police == "impact":
            ini = b.get("initiale", True)
            size = min(hmax / 0.79, 420)
            while size > 14 and max(larg_impact(" ".join(m for m, _ in l), size, ini) for l in lignes) > wmax: size -= 2
            ch = haut_impact(size); pitch = ch * 1.16
            top = b["y"] - (pitch * (len(lignes) - 1) + ch) / 2
            for i, l in enumerate(lignes):
                out.append(dict(mots=l, size=size, w=larg_impact(" ".join(m for m, _ in l), size, ini), h=ch, y=top + i * pitch + ch / 2))
        else:
            etire = b.get("etire", 2.0); hs = []
            for l in lignes:
                m = ligne_didone(" ".join(x for x, _ in l), int(wmax), int(hmax), etire); hs.append(m.shape[0])
            gap = 0.07 * max(hs); tot = sum(hs) + gap * (len(hs) - 1); y = b["y"] - tot / 2
            for l, hh in zip(lignes, hs):
                out.append(dict(mots=l, size=0, w=wmax, h=hh, y=y + hh / 2)); y += hh + gap
        return out

    def verifier_style(self):
        e = self.e; plans = e["plans"]; self._mep = {}
        if plans[0]["type"] != "mots": raise Erreur("le premier plan est un carton de mots, texte à la 1re image")
        prem = [t for b in plans[0]["blocs"] for l in self.lignes_bloc(b) for _, t in l["mots"]]
        if not prem or min(prem) > 0.12: raise Erreur("premier plan : un mot doit s'afficher dès la 1re image (≤ 0,12 s)")
        if plans[-1]["type"] != "silhouette": print("  ! dernier plan = carton de mots (règle rétention du lot 11 : la figure sur le dernier plan)")
        if self.DROP > 5.0: print(f"  ! drop à {self.DROP:.2f} s (règle rétention du lot 11 : 5 s au plus)")
        for pl in plans:
            if pl["type"] not in ("mots", "silhouette"): raise Erreur(f"{pl['id']} : type mots ou silhouette")
            if pl["type"] == "silhouette":
                if not pl.get("figures"): raise Erreur(f"{pl['id']} : figures [src, t, pt, echelle]")
                for fg in pl["figures"]:
                    if fg["src"] not in e["sources"]: raise Erreur(f"{pl['id']} : source {fg['src']} inconnue")
                    if not all(k in fg for k in ("t", "pt", "echelle")): raise Erreur(f"{pl['id']} : figure sans t, pt ou echelle")
            for b in pl.get("blocs", []): self.verifier_bloc(pl, b)
        self.credit = None
        if e.get("credit"):
            c = e["credit"]; self.credit = {"lignes": c["lignes"], "police": "impact", "couleur": "blanc", "y": c.get("y", 1330), "w": c.get("w", 640),
                                           "h": c.get("h", 40), "initiale": False, "t": 0.0}
            self.verifier_bloc({"id": "credit"}, self.credit); self._cache_credit = {}

    def lignes_bloc(self, b): return self.mise_en_page(b)

    def verifier_bloc(self, pl, b):
        if b.get("police", "impact") not in ("impact", "didone") or b.get("couleur", "blanc") not in COULEURS:
            raise Erreur(f"{pl['id']} : police impact|didone, couleur blanc|rouge|noir")
        ls = self.mise_en_page(b)
        haut = min(l["y"] - l["h"] / 2 for l in ls); bas = max(l["y"] + l["h"] / 2 for l in ls)
        if haut < YMIN - 1 or bas > YMAX + 1:
            raise Erreur(f"{pl['id']} : texte {[m for l in ls for m, _ in l['mots']][:3]}… hors zone sûre TikTok en hauteur (y {haut:.0f}-{bas:.0f}, permis {YMIN:.0f}-{YMAX:.0f})")
        wmax = max(l["w"] for l in ls)
        if b.get("geant"):
            if wmax > W * (1 + 2 * ROGNE): raise Erreur(f"{pl['id']} : bloc géant trop large ({wmax:.0f} px), 6 % de rognage par côté au plus")
        elif wmax > XMAX - XMIN + 1:
            raise Erreur(f"{pl['id']} : texte de {wmax:.0f} px de large > {XMAX - XMIN:.0f} (zone sûre) : mettre geant: true si c'est un mot géant voulu")

    # ----- rendu d'un bloc à l'instant t -----
    def masque_bloc(self, b, t, cache):
        """(masque H×W, centre) du bloc au temps timeline t ; None si rien de visible."""
        ls = self.mise_en_page(b); police = b.get("police", "impact"); ini = b.get("initiale", True)
        vis = []
        for l in ls:
            mv = [(m, tm) for m, tm in l["mots"] if t >= tm - 1e-3]
            if police == "didone": mv = l["mots"] if mv else []                 # didone : ligne entière quand son 1er mot arrive
            vis.append(mv)
        if not any(vis): return None
        cle = (id(b), tuple(tuple(m for m, _ in v) for v in vis))
        if cle not in cache:
            c = np.zeros((H, W), np.float32); dx = b.get("dx", 0)
            for l, mv in zip(ls, vis):
                if not mv: continue
                if police == "impact":
                    m = ligne_impact([x for x, _ in mv], l["size"], ini)
                    full = l["w"]; x_left = (W - full) / 2 + dx                 # alignée à gauche dans le bloc, le bloc est centré
                    poser(c, m, x_left + m.shape[1] / 2, l["y"] + (m.shape[0] - l["h"]) * 0.0)
                else:
                    m = ligne_didone(" ".join(x for x, _ in mv), int(b.get("w", 640)), int(b.get("h", 240)), b.get("etire", 2.0))
                    poser(c, m, W / 2 + dx, l["y"])
            ang = b.get("angle", 0.0)
            if ang: c = cv2.warpAffine(c, cv2.getRotationMatrix2D((W / 2, b["y"]), ang, 1.0), (W, H))
            cache[cle] = c
        return cache[cle], max(tm for v in vis for _, tm in v)

    def calque_texte(self, img, blocs, t, f_plan, cache, zoom=1.0):
        for b in blocs:
            r = self.masque_bloc(b, t, cache)
            if r is None: continue
            a, t_der = r
            e = ease_out(min((t - t_der) * FPS / 3.0, 1.0)); s = (1.10 - 0.10 * e) * zoom   # entrée sèche : 110 % -> 100 % en 3 images, puis poussée lente du plan
            if abs(s - 1.0) > 0.0005: a = cv2.warpAffine(a, cv2.getRotationMatrix2D((W / 2, b["y"]), 0, s), (W, H))
            a = (a * min(1.0, 0.5 + e))[..., None]
            img = img * (1 - a) + hexc(COULEURS[b.get("couleur", "blanc")]) * a
        return img

    def attribution(self, img, t):
        if not self.credit or t >= self.DROP: return img
        a = self.masque_bloc(self.credit, t, self._cache_credit)[0][..., None] * 0.85
        return img * (1 - a) + hexc(COULEURS["blanc"]) * a

    def audio(self):
        """Mix du socle, puis limiteur : les impacts orchestraux dépassent de 2 dB à l'encodage AAC (crête vue à -0,1 dBFS sur B1)."""
        super().audio()
        import subprocess
        mix = self.out / f"{self.id}-mix.wav"; tmp = self.out / "tmp_lim.wav"
        subprocess.run([socle.FF, "-v", "error", "-y", "-i", str(mix), "-af", "alimiter=limit=0.7:attack=1:release=20:level=false", "-c:a", "pcm_s24le", str(tmp)], check=True)
        tmp.replace(mix)

    # ----- plans -----
    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]; frames = []
        cache = {}
        blocs = [dict(b, t=b.get("t", 0.0) + a / FPS) if "mots" not in b else b for b in pl.get("blocs", [])]
        fond = hexc(pl.get("fond", FOND_NOIR if pl["type"] == "mots" else FOND_ROUGE))
        figures = self.figures(pl) if pl["type"] == "silhouette" else []
        battements = [fr(x) for x in self.temps()]
        for i in range(n):
            f = a + i; t = f / FPS; u = i / max(n - 1, 1)
            img = np.ones((H, W, 3), np.float32) * fond
            for fg in figures: img = self.coller_figure(img, fg, i, u, f, battements, pl.get("punch", False))
            img = self.calque_texte(img, blocs, t, f, cache, 1 + (pl.get("pousse_texte", 1.04) - 1) * u)
            if pl["type"] == "mots" or a < self.DROPF: img = self.attribution(img, t)
            if a == self.DROPF and i < 5:                                         # flash court sur le drop
                k = (1 - i / 5) ** 2; img = np.clip(img + k * 0.75, 0, 1)
            if dernier and i >= n - FONDU: img = img * ((n - 1 - i) / FONDU) ** 1.5
            frames.append(img)
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:5} {n:3} im  ({pl['type']}{', ' + str(len(figures)) + ' silhouette(s)' if figures else ''})")

    def figures(self, pl):
        """Silhouettes du plan : pour chaque figure, masques affinés (contrôlés) + image sombre par image."""
        out = []
        for j, fg in enumerate(pl["figures"]):
            s = self.sources(fg["src"]); zone = fg.get("zone") or s.get("zone", [0, 0, 1920, 1080]); x0, y0, x1, y1 = [int(v) for v in zone]
            raw = self.images(fg["src"], fg["t"], pl["n"])
            ms = decoupe_masques(raw, (x0, y0, x1, y1), fg["pt"], str(self.cache / ("perso/%s_%d_%.3f_%d" % (pl["id"], j, fg["t"], pl["n"]))))
            ms = self.affiner(ms)                                                       # holes filled, stairs smoothed, stable over time
            cs = [controle(m) for m in ms]; mx = {k: max(c[k] for c in cs) for k in ("gauche", "droite", "haut", "morceaux")}
            if mx["gauche"] > 0.02 or mx["droite"] > 0.02 or mx["haut"] > 0.02:
                raise Erreur(f"{pl['id']} figure {j} : membre ou tête coupé par la zone {mx} : élargir la zone ou changer d'instant (t)")
            (self.d / "planches").mkdir(exist_ok=True)                                  # planche de contrôle : découpe sur magenta, à regarder
            planche(raw, ms, (x0, y0, x1, y1), str(self.d / f"planches/detourage-{pl['id']}-{j}.png"), n=6, larg=300)
            ton = fg.get("ton", 0.10); rgbs = []
            for im, m in zip(raw, ms):
                c = im[y0:y1, x0:x1]; g = 0.114 * c[..., 0] + 0.587 * c[..., 1] + 0.299 * c[..., 2]
                if (m > 0.5).any():
                    lo, hi = np.percentile(g[m > 0.5], [2, 98]); g = np.clip((g - lo) / max(hi - lo, 0.05), 0, 1)
                d = (0.016 + ton * np.clip(g, 0, 1) ** 1.3).astype(np.float32)          # aplat presque noir, trace de relief comme sur la réf
                rgbs.append(d)
            xs = [np.where(m.any(0))[0] for m in ms[:5]]; cx = float(np.mean([(x.min() + x.max()) / 2 for x in xs if len(x)]))
            out.append(dict(masques=ms, gris=rgbs, cx=cx, hbox=y1 - y0, wbox=x1 - x0, echelle=fg["echelle"], dx=fg.get("dx", 0), pousse=fg.get("pousse", 1.04), bas=fg.get("bas", 0)))
        return out

    @staticmethod
    def sans_micro(raw, ms, box):
        """Drop the gooseneck cable (gold) from the outline and hide the handheld mic: the foam is an interior
        hole, filled so the chest stays whole, and those pixels are inpainted so the control sheet does not show them."""
        x0, y0, x1, y1 = box
        imgs, masks = [], []
        for im, m in zip(raw, ms):
            c = im[y0:y1, x0:x1]
            c8 = (np.clip(c, 0, 1) * 255).astype(np.uint8) if c.max() <= 1.5 else c.astype(np.uint8)
            b, g, r = [c8[:, :, k].astype(np.int16) for k in range(3)]
            ys = np.where(m > 0.4)[0]
            top = int(ys.min()) if len(ys) else 0
            bot = int(ys.max()) if len(ys) else c8.shape[0]
            H = max(bot - top, 1)
            # Cable only, below the chest: forehead highlights are the same hue and must stay.
            band = np.zeros(m.shape[:2], np.uint8); band[int(top + 0.62 * H):, :] = 1
            gold = ((r > 185) & (g > 150) & (b < 180) & (r > b + 35) & (g > b + 15) & (band > 0)).astype(np.uint8)
            gold = cv2.dilate(gold, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
            gold = (gold > 0) & (band > 0)
            gold = gold.astype(np.uint8)
            dark = ((r < 50) & (g < 50) & (b < 55)).astype(np.uint8)
            n, lab, st, cent = cv2.connectedComponentsWithStats(dark, 8)
            mic = np.zeros(m.shape[:2], np.uint8)
            for j in range(1, n):
                area, w, h = st[j, cv2.CC_STAT_AREA], st[j, cv2.CC_STAT_WIDTH], st[j, cv2.CC_STAT_HEIGHT]
                cy = cent[j][1]
                if 1500 < area < 4500 and 40 < w < 110 and 70 < h < 150 and top + 0.36 * H < cy < top + 0.52 * H:
                    mic[lab == j] = 1
            mic = cv2.dilate(mic, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
            mm = np.where(gold > 0, 0, m)
            mm = (mm > 0.5).astype(np.uint8)
            n2, lab2, st2, _ = cv2.connectedComponentsWithStats(mm, 8)
            if n2 > 1:
                mm = (lab2 == 1 + int(np.argmax(st2[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
            inv = 1 - mm; n3, lab3, st3, _ = cv2.connectedComponentsWithStats(inv, 4)
            hh, ww = mm.shape
            for j in range(1, n3):
                x, y, w, h, _a = st3[j]
                if x > 0 and y > 0 and x + w < ww and y + h < hh: mm[lab3 == j] = 1
            f = cv2.GaussianBlur(mm.astype(np.float32), (0, 0), 2.2)
            f = np.clip((f - 0.45) * 5 + 0.5, 0, 1).astype(np.float32)
            kill = (((gold > 0) | (mic > 0)) & (f > 0.15)).astype(np.uint8) * 255
            inp = cv2.inpaint(c8, cv2.dilate(kill, np.ones((3, 3), np.uint8)), 3, cv2.INPAINT_TELEA)
            full = im.copy()
            full[y0:y1, x0:x1] = inp.astype(np.float32) / 255.0
            masks.append(f); imgs.append(full)
        return imgs, masks

    @staticmethod
    def affiner(ms):
        """Détourage propre : trous et fentes bouchés, excroissances fines (câble du micro, mèches isolées) retirées, escaliers du masque
        lissés (flou gaussien puis seuil doux), léger lissage dans le temps. Rend des masques flottants 0-1 à bords nets et arrondis."""
        sortie = []
        for m in ms:
            b = TypoGeante.boucher(m)
            b = (b > 0.5).astype(np.uint8)
            b = cv2.morphologyEx(b, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13)))   # câble, pointes
            n, lab, st, _ = cv2.connectedComponentsWithStats(b, 8)                                             # une seule forme (la plus grosse)
            if n > 2: b = (lab == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
            f = cv2.GaussianBlur(b.astype(np.float32), (0, 0), 4.0)                                            # escaliers -> courbes
            sortie.append(f)
        k = np.array([1, 2, 3, 2, 1], np.float32); k /= k.sum(); n = len(sortie); lis = []
        for i in range(n):
            acc = sum(k[d + 2] * sortie[min(max(i + d, 0), n - 1)] for d in range(-2, 3)); lis.append(acc)
        return [np.clip((a - 0.5) * 6 + 0.5, 0, 1).astype(np.float32) for a in lis]                          # seuil doux : bord net, anti-crénelé

    @staticmethod
    def boucher(m):
        """Silhouette pleine : trous fermés (composantes du fond qui ne touchent pas le bord) et fentes fines refermées."""
        b = (m > 0.5).astype(np.uint8)
        b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)))
        n, lab, st, _ = cv2.connectedComponentsWithStats(1 - b, 4); h, w = b.shape
        for j in range(1, n):
            x, y, ww, hh, _a = st[j]
            if x > 0 and y > 0 and x + ww < w and y + hh < h: b[lab == j] = 1
        return np.maximum(m, cv2.GaussianBlur(b.astype(np.float32), (0, 0), 1.0))

    def coller_figure(self, img, fg, i, u, f, battements, punch):
        s = fg["echelle"] * (1 + (fg["pousse"] - 1) * u)
        if punch:                                                                 # +3,5 % sur chaque temps, retombe en 5 images
            for b in battements:
                if 0 <= f - b < 5: s *= 1 + 0.035 * (1 - (f - b) / 5) ** 2; break
        tx = W / 2 + fg["dx"] - fg["cx"] * s; ty = H + fg["bas"] - fg["hbox"] * s
        M = np.float32([[s, 0, tx], [0, s, ty]])
        a = cv2.warpAffine(fg["masques"][i], M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        a = cv2.GaussianBlur(a, (0, 0), 1.2); a = np.clip((a - 0.5) * 5 + 0.5, 0, 1)[..., None]      # contour net sur le canvas, anti-crénelé
        d = cv2.warpAffine(fg["gris"][i], M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)[..., None]
        return img * (1 - a) + d * a


if __name__ == "__main__":
    socle.lancer(TypoGeante, sys.argv[1:], __doc__)
