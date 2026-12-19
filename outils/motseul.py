#!/usr/bin/env python3
"""Générateur du style « un mot par temps » : serif géant sur b-roll sombre. Un edit = un fichier edit.json.

Recette de référence (@altxneu, « FOLLOW THE MONEY », fiche inspis/2026-12-12 altxneu - un mot par temps serif.md ; premier edit : lot12 U1) :
un SEUL mot à l'écran à la fois, centré, serif classique à fort contraste (Didot Bold, proche de Playfair Display Bold) blanc, corps
constant (ni rognage ni mot qui change de taille), le mot fort en rouge DA #E4002B ; le mot tombe quand la figure le dit (timings mot à
mot Whisper) et reste jusqu'au mot suivant ; fond = plans réels assombris (gamma jusqu'à ≈ 10 % de luminance moyenne, désaturé, vignette
forte, grain, poussée lente), jamais d'image IA. Avant le drop : plan synchro de la figure dès 0,0 s (voix audible, 1er mot dès la
1re image), puis b-roll sombre pendant que sa voix continue (coupes sur un mot, `fin_mot`). Au drop : flash + mot rouge « plein cadre »
(corps agrandi, 62 % de la largeur au plus) puis rafale de plans sur les demi-temps où le mot reste (un mot peut tenir plusieurs plans),
dernier plan = la figure (boucle), le mot final tenu, fondu au noir. Pas de signature ni de logo (la signature de la réf tombe sous
l'interface TikTok).
Règles rétention du lot 11 contrôlées ici : 10-14 s, drop ≤ 5 s, figure synchro dès 0,0 s, phrase finie avant le drop, 1 à 3 mots rouges,
mots affichés tirés de la phrase, mot ≤ 62 % de la largeur (66 % avec la pop), dans y 0,12-0,75.

Usage : python motseul.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=A,B]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
        (déplacé le 12/12 dans ~/.claude/_desactive-2026-11-12/skills/resolve-studio-editor/.venv/bin/python)
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json, son.json,
out/apercu-<id>.mp4 (540×960, copie dans preview/ pour verif_apercu.sh) + planche.jpg. HD : hd.py <id> <lotN> puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  mots écrits comme à l'écran (majuscules, apostrophe ’) ; rouge [i…] : mots rouges de la phrase (1 à 3 mots rouges au total, rafale comprise) ;
  em (corps commun des mots, px ; défaut : le plus grand corps qui garde le mot seul le plus long à 62 % de la largeur, 230 au plus ; un groupe trop large est réduit à son tour) ;
  y (centre vertical des mots, fraction de la hauteur, défaut 0,56) ;
  sources {CLE: {…, zone [x0,y0,x1,y1]}} : partie utilisable de l'image 1920×1080, sans logo ni bandeau ;
  plans, chacun : id, type (plan), fin | fin_mot, pourquoi, src, t (« synchro » ou temps source), visage [x,y] | fixe [x,y] | auto,
    vh, zoom [début, fin] (défaut [1, 1.06]), dx, haut, ralenti, zone, pousse, punch,
    cible (luminance moyenne visée après assombrissement, défaut 0,10 ; gamma automatique, ou `gamma` fixé) ; exposition (gain avant gamma, défaut 1),
    sat (saturation, défaut 0,8), teinte [b,g,r] (défaut un peu chaud), projecteur [cx, cy, rx, ry, plancher] (fractions de l'image : lumière
    qui reste sur la figure, le fond tombe au plancher, défaut 0,15),
    textes [{mots: [i0, i1]}] : mots de la phrase affichés dans ce plan (avant le drop, un mot à la fois, chacun à son temps) ;
    mot (après le drop) : mot ou groupe tiré de la phrase, posé sur la 1re image du plan ; un même `mot` sur plans qui se suivent = tenu
      sans nouvelle entrée (même corps) ; rouge (true) ; plein (true) : mot agrandi + flash rouge, à poser sur le plan du drop.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools, shutil
import socle
from socle import Edit, Erreur, W, H, FPS, HG, skey, write_mov, crop_916
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
import framing
from fx import vignette, ease_out

# Tête entière avec un peu d'air (réglages aura.py).
framing.head_box = lambda f: (f[0] - 0.12 * f[2], f[1] - 0.5 * f[3], f[0] + 1.12 * f[2], f[1] + 1.2 * f[3])
framing.view_for = functools.partial(framing.view_for, margin=0.04)

ROUGE = (0xE4, 0x00, 0x2B)                     # rouge DA du compte (la réf : #DD2628)
BLANC = (0xFF, 0xFF, 0xFF)                     # la réf : #FEFDFD
SERIF = ("/System/Library/Fonts/Supplemental/Didot.ttc", 2)    # Didot Bold
LARGEUR_MAX = 0.62                             # mot ≤ 62 % de la largeur ; pop 1,06 -> 66 % (zone sûre x 0,17-0,83)
POP, POP_PLEIN = 1.06, 1.10
YMIN, YMAX = 0.12 * H, 0.75 * H
FONDU = 18                                     # images de fondu au noir à la fin
LEAD = 0.02                                    # le mot apparait 20 ms avant son temps Whisper
VIG = None


def apostrophe(s): return s.replace("'", "’")
def nettoyer(s): return apostrophe(s).rstrip(".,;:!?")
def norm(m): return "".join(c for c in apostrophe(m).upper() if c.isalnum() or c == "’")


# ---------------- texte ----------------
@functools.lru_cache(None)
def police(px): return ImageFont.truetype(SERIF[0], max(8, int(round(px))), index=SERIF[1])

def largeur(mot, em): return police(em).getlength(mot)

@functools.lru_cache(None)
def calque(mot, em, yc):
    """Mot centré en (W/2, yc) : (alpha, ombre) pleine image, float32."""
    f = police(em); im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = d.textbbox((0, 0), mot, font=f); cap = d.textbbox((0, 0), "H", font=f)
    d.text(((W - (x1 - x0)) / 2 - x0, yc - (cap[3] + cap[1]) / 2), mot, font=f, fill=255)
    a = np.asarray(im, np.float32) / 255
    return a, np.clip(cv2.GaussianBlur(a, (0, 0), em * 0.14) * 1.6, 0, 1) * 0.8

def poser_mot(img, mot, col, em, yc, age, plein=False):
    """Entrée : pop 106 % -> 100 % en 4 images (110 % pour le mot plein cadre), fondu d'apparition en 2 images."""
    alpha, sh = calque(mot, em, yc)
    amp = (POP_PLEIN if plein else POP) - 1; e = ease_out(min((age + 1) / 4.0, 1.0)); s = 1 + amp * (1 - e)
    if s > 1.0005:
        M = cv2.getRotationMatrix2D((W / 2, yc), 0, s); alpha = cv2.warpAffine(alpha, M, (W, H)); sh = cv2.warpAffine(sh, M, (W, H))
    k = 1.0 if plein else min((age + 1) / 2.0, 1.0)
    img = img * (1 - sh[..., None] * k)
    return img * (1 - alpha[..., None] * k) + np.array(col[::-1], np.float32) / 255 * alpha[..., None] * k


# ---------------- image : sombre ----------------
def gamma_pour(frames, cible):
    """Gamma qui ramène la luminance moyenne des images échantillonnées à `cible` (jamais plus clair)."""
    ys = []
    for f in frames:
        s = cv2.resize(f, (96, 170), interpolation=cv2.INTER_AREA); ys.append((s @ np.array([0.114, 0.587, 0.299], np.float32)).ravel())
    y = np.concatenate(ys); lo, hi = 1.0, 7.0
    for _ in range(16):
        g = (lo + hi) / 2
        if (y ** g).mean() > cible: lo = g
        else: hi = g
    return float(max(1.0, (lo + hi) / 2))

@functools.lru_cache(None)
def projecteur(cx, cy, rx, ry, plancher):
    """Masque de lumière : 1 au centre (fractions de l'image), `plancher` loin du centre (ellipse gaussienne)."""
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    m = np.exp(-(((x / W - cx) / rx) ** 2 + ((y / H - cy) / ry) ** 2))
    return (plancher + (1 - plancher) * m)[..., None].astype(np.float32)

def sombre(bgr, g, k, sat, teinte, spot, rng):
    """Exposition, gamma, désaturation, teinte chaude à peine, projecteur sur la figure (si donné), vignette forte, grain."""
    global VIG
    if VIG is None: VIG = vignette(np.ones((H, W, 3), np.float32), 0.62, 2.0)
    img = np.clip(bgr * k, 0, 1) ** g
    y = (img @ np.array([0.114, 0.587, 0.299], np.float32))[..., None]
    img = (y + sat * (img - y)) * np.array(teinte, np.float32)
    if spot is not None: img = img * projecteur(*spot)
    return np.clip(img * VIG + rng.normal(0, 0.012, (H, W, 1)).astype(np.float32), 0, 1)


# ---------------- l'edit ----------------
class MotSeul(Edit):
    STYLE = "Un mot par temps"
    MAX_S = 14.0
    MIN_S = 10.0
    DROP_MAX = 5.0
    TEMPS_MIN = 0.5               # plan d'un demi-temps au moins (rafale)
    SOUS_VOIX_DB = -15
    DEBUT_DB = -22
    PASSE_BAS_HZ = 500
    FONDU_S = 0.6

    def preparer(self):
        e = self.e; rouge = set(e.get("rouge", []))
        seuls = [nettoyer(m) for m, _ in self.mots] + [apostrophe(pl["mot"]) for pl in e["plans"] if pl.get("mot") and " " not in pl["mot"]]
        self.em = e.get("em") or min(230, int(LARGEUR_MAX * W / max(largeur(m, 100) for m in seuls) * 100))
        self.yc = e.get("y", 0.56) * H
        # mots de la phrase : le mot reste jusqu'au suivant, le dernier jusqu'au drop
        self.sched = sorted(({"i": i, "mot": nettoyer(self.mots[i][0]), "col": ROUGE if i in rouge else BLANC}
                             for pl in e["plans"] for b in pl.get("textes", []) for i in range(*b["mots"])), key=lambda s: s["i"])
        for k, s in enumerate(self.sched):
            s["t0"] = 0.0 if k == 0 else self.mots[s["i"]][1] - LEAD
            s["t1"] = self.mots[self.sched[k + 1]["i"]][1] - LEAD if k + 1 < len(self.sched) else self.DROP
        # mots de la rafale (après le drop) : un même `mot` sur des plans qui se suivent reste posé
        self.raf = {}; prec = None
        for pl in e["plans"]:
            m = pl.get("mot")
            if m:
                suite = prec is not None and prec["mot"] == apostrophe(m) and prec["rouge"] == bool(pl.get("rouge")) and not pl.get("plein")
                d = dict(mot=apostrophe(m), rouge=bool(pl.get("rouge")), plein=prec["plein"] if suite else bool(pl.get("plein")), a=prec["a"] if suite else pl["a"])
                self.raf[pl["id"]] = d; prec = d
            else: prec = None

    def verifier_style(self):
        self.preparer(); e = self.e; plans = e["plans"]
        d = self.FIN / FPS
        if d < self.MIN_S: raise Erreur(f"{d:.2f} s : 10 s au moins (règle rétention lot 11)")
        if self.DROP > self.DROP_MAX: raise Erreur(f"drop à {self.DROP:.2f} s : 5 s au plus (règle rétention lot 11)")
        p0 = plans[0]
        if not p0.get("synchro") or e["voix"]["a"] != 0 or p0["a"] != 0:
            raise Erreur("1er plan : la figure en synchro dès 0,0 s, voix audible dès 0 s (règle rétention lot 11)")
        for pl in plans:
            if pl["type"] != "plan": raise Erreur(f"{pl['id']} : type plan seulement")
            if not (pl.get("visage") or pl.get("fixe") or pl.get("auto")): raise Erreur(f"{pl['id']} : visage, fixe ou auto")
            if pl["a"] >= self.DROPF and pl.get("textes"): raise Erreur(f"{pl['id']} : après le drop, `mot` (pas `textes`)")
            if pl["a"] < self.DROPF and pl.get("mot"): raise Erreur(f"{pl['id']} : avant le drop, `textes` (les mots de la phrase, au rythme de la voix)")
        if [s["i"] for s in self.sched] != list(range(len(self.mots))):
            raise Erreur("un mot à la fois : chaque mot de la phrase dans un plan d'avant le drop, une seule fois, dans l'ordre")
        phrase = {norm(m) for m, _ in self.mots}
        for pl in plans:
            if pl.get("mot") and not {norm(x) for x in pl["mot"].split()} <= phrase:
                raise Erreur(f"{pl['id']} : « {pl['mot']} » n'est pas dans la phrase")
        rouges = {norm(self.mots[i][0]) for i in e.get("rouge", [])} | {norm(x) for v in self.raf.values() if v["rouge"] for x in v["mot"].split()}
        if not 1 <= len(rouges) <= 3: raise Erreur(f"{len(rouges)} mots rouges {sorted(rouges)} : 1 à 3 (DA)")
        dp = [pl for pl in plans if pl.get("plein")]
        if len(dp) != 1 or dp[0]["a"] != self.DROPF or not dp[0].get("rouge"):
            raise Erreur("un seul mot « plein » : rouge, posé sur le plan du drop")
        mp = apostrophe(dp[0]["mot"]); self.em_plein = min(int(0.60 * W / largeur(mp, 100) * 100), int(self.em * 1.6))
        if largeur(mp, self.em_plein) * POP_PLEIN > 0.66 * W: raise Erreur("mot plein cadre trop large")
        cap = police(self.em_plein).getbbox("H"); hh = (cap[3] - cap[1]) * POP_PLEIN
        if self.yc - hh / 2 < YMIN or self.yc + hh / 2 > YMAX: raise Erreur("mot hors de la zone sûre verticale (y 0,12-0,75) : changer `y`")
        print(f"  corps des mots {self.em} px, mot plein cadre {self.em_plein} px, centre y {self.yc / H:.2f}")

    def em_pour(self, mot, base):
        """Corps commun ; un groupe trop large (ex. « DE L’OMBRE ») est réduit pour tenir à 62 % de la largeur, jamais rogné."""
        return min(base, int(LARGEUR_MAX * W / largeur(mot, 100) * 100))

    def etat_mot(self, pl, t):
        """(mot, couleur, corps, âge en images, plein) au temps timeline t, ou None."""
        if pl["a"] < self.DROPF:
            for s in self.sched:
                if s["t0"] - 1e-6 <= t < s["t1"] - 1e-6: return s["mot"], s["col"], self.em_pour(s["mot"], self.em), int(round((t - max(s["t0"], 0)) * FPS)), False
            return None
        v = self.raf.get(pl["id"])
        if not v: return None
        return v["mot"], ROUGE if v["rouge"] else BLANC, self.em_pour(v["mot"], self.em_plein if v["plein"] else self.em), int(round(t * FPS)) - v["a"], v["plein"]

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]
        pl.setdefault("zoom", [1.0, 1.06])
        raw, views = self.cadrer(pl, haut=0.16)
        base = lambda i: crop_916(raw[i], *views[i])
        k = pl.get("exposition", 1.0)
        g = pl.get("gamma") or gamma_pour([np.clip(base(i) * k, 0, 1) for i in sorted({0, n // 2, n - 1})], pl.get("cible", 0.10))
        sat, teinte, spot = pl.get("sat", 0.8), pl.get("teinte", [0.96, 0.99, 1.02]), pl.get("projecteur")
        if spot: spot = tuple(spot) if len(spot) == 5 else tuple(spot) + (0.15,)
        def frames():
            for i in range(n):
                t = (a + i) / FPS
                img = sombre(base(i), g, k, sat, teinte, spot, np.random.default_rng(skey(pl["id"]) * 1000 + i))
                m = self.etat_mot(pl, t)
                if m:
                    mot, col, em, age, plein = m; img = poser_mot(img, mot, col, em, self.yc, age, plein)
                if a == self.DROPF and i < 6:                                    # flash du drop : blanc 1 image puis lavis rouge (la lettre rouge reste lisible)
                    fk = (1 - i / 6) ** 2
                    if i == 0: img = np.clip(img + 0.30, 0, 1)
                    img = img * (1 - 0.30 * fk) + np.array(ROUGE[::-1], np.float32) / 255 * 0.30 * fk
                if dernier and i >= n - FONDU: img = img * ((n - 1 - i) / FONDU) ** 1.5
                yield img
        write_mov(frames(), self.out / pl["clip"])
        print(f"  {pl['id']:7} {n:3} im  vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}  gamma {g:.2f}")

    def apercu(self):
        super().apercu()
        src = HG / f"preview/apercu-{self.id}.mp4"
        if src.exists(): shutil.copy(src, self.out / f"apercu-{self.id}.mp4")


if __name__ == "__main__":
    socle.lancer(MotSeul, sys.argv[1:], __doc__)
