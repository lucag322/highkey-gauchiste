#!/usr/bin/env python3
"""Générateur du style aura N&B : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (A1-A10, L1 validés ; dernier modèle lot5 A10 Panot) : plans 9:16 plein écran recadrés sur le
visage (tête entière, jamais coupée, logos hors fenêtre), N&B contrasté adouci avec glow sur les hautes lumières,
vignette et grain ; on commence sur l'image (plus d'écran noir « aura », Luca 30/10) : plan synchro où la figure dit
sa phrase, sous-titres Arial Black blancs mot à mot (mot-clé rouge), musique baissée sous la voix ; au drop, flash
lumineux, puis coupes sur les kicks réels, plans de 2 temps ou plus, poussée lente avant seulement (le cadre se
resserre si la caméra source recule, jamais de dézoom), entrée en whip vertical, ralenti de fin et fondu au noir.
15 s max. Mélenchon : carton final « JEAN-LUC MÉLENCHON » / « 2027 ».

Usage : python aura.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=doigt,fin]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> (ralentis déjà interpolés) puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  sources {CLE: {…, zone [x0,y0,x1,y1]}} : partie utilisable de l'image 1920×1080, sans logo ni bandeau ;
  rouge [i…] : indices des mots en rouge (mot-clé) ;
  plans, chacun : id, type (plan | carton), fin, pourquoi ;
    plan : src, t (« synchro » ou temps source), visage [x,y] (px source, visage suivi) ou fixe [x,y] (sans visage),
      vh (hauteur de vue de départ, px source), zoom [début, fin] (défaut [1, 1.05]), dx (tête décalée, fraction de
      la largeur de vue, vers le bord opposé au geste), haut (marge au-dessus de la tête, défaut 0.12),
      ralenti (pourcentage de vitesse, 30-99), effet (cut | whip), blanc (blanc max, défaut 0.87),
      zone (remplace celle de la source pour ce plan, ex. plan large de salle) ;
      textes [{mots: [i0, i1], y, h, nouvelle}] : une ligne de sous-titre (mots i0 à i1-1, chacun à son temps),
        y = centre de la ligne et h = taille ; sans y, sous la ligne d'avant ; nouvelle: true efface les lignes
        d'avant quand son premier mot arrive ;
    carton : lignes [texte, …] sur fond noir (dernière ligne rouge).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools
import socle
from socle import Edit, Erreur, W, H, FPS, fr, skey, write_mov, crop_916
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import framing
from fx import gblur, motion_blur, vignette, ease_out

# Tête entière avec un peu d'air (réglages A10).
framing.head_box = lambda f: (f[0] - 0.12 * f[2], f[1] - 0.5 * f[3], f[0] + 1.12 * f[2], f[1] + 1.2 * f[3])
framing.view_for = functools.partial(framing.view_for, margin=0.04)
ROUGE, BLANC = (0xE4, 0x00, 0x2B), (255, 255, 255)
F_BLACK = "/System/Library/Fonts/Supplemental/Arial Black.ttf"
TXT_W = 630                                    # zone sûre TikTok : bloc texte x 0,17-0,83 (entrée à 112 % comprise)
YMIN, YMAX = 0.12 * H, 0.75 * H
FONDU = 12                                     # images de fondu au noir à la fin


# ---------------- image ----------------
def grade(bgr, blanc, rng):
    """N&B contrasté adouci, glow sur les hautes lumières, vignette, grain (genA8 / A10)."""
    g = (0.114 * bgr[..., 0] + 0.587 * bgr[..., 1] + 0.299 * bgr[..., 2])
    g = np.clip((g - 0.02) / 0.96, 0, 1)
    g = g ** 0.82
    g = 0.78 * g + 0.22 * (g * g * (3 - 2 * g))
    g = g / (1 + 0.18 * g) * 1.18
    small = cv2.resize(g, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    hi = np.clip(small - 0.70, 0, None) * 1.5
    glow = cv2.resize(cv2.GaussianBlur(hi, (0, 0), 9), (W, H)) * 0.25
    soft = cv2.resize(cv2.GaussianBlur(small, (0, 0), 4), (W, H))
    g = 1 - (1 - g) * (1 - 0.10 * soft) + glow
    g = vignette(g[..., None], 0.30, 2.4)[..., 0]
    g = 0.035 + np.clip(g, 0, 1) * (blanc - 0.035)
    g = g + rng.normal(0, 0.016, g.shape).astype(np.float32)
    return np.repeat(np.clip(g, 0, 1)[..., None], 3, 2)

# ---------------- texte ----------------
def police(size): return ImageFont.truetype(F_BLACK, max(8, int(size)))

def ajuste(txt, maxw, start):
    s = start
    while police(s).getlength(txt) > maxw: s -= 4
    return s

def dessiner(items, echelle_der=1.0, alpha_der=1.0):
    """Mots Arial Black, contour noir + ombre douce ; le dernier arrivé entre à 112 % et s'allume."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay); ds = ImageDraw.Draw(sh)
    for k, it in enumerate(items):
        der = k == len(items) - 1; sc = echelle_der if der else 1.0
        f = police(it["size"] * sc); sw = max(4, int(it["size"] * 0.045))
        x = it["x"] + (police(it["size"]).getlength(it["w"]) - f.getlength(it["w"])) / 2
        x0, y0, x1, y1 = d.textbbox((0, 0), it["w"], font=f); y = it["yc"] - (y1 - y0) / 2 - y0
        a = int(255 * (alpha_der if der else 1.0))
        ds.text((x, y + it["size"] * 0.05), it["w"], font=f, fill=(0, 0, 0, int(a * 0.78)), stroke_width=sw * 3, stroke_fill=(0, 0, 0, int(a * 0.78)))
        d.text((x, y), it["w"], font=f, fill=it["col"] + (a,), stroke_width=sw, stroke_fill=(0, 0, 0, a))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    return np.asarray(Image.alpha_composite(sh, lay)).astype(np.float32) / 255

def over_rgba(img_bgr, rgba):
    a = rgba[..., 3:4]; return img_bgr * (1 - a) + rgba[..., 2::-1] * a


# ---------------- l'edit ----------------
class Aura(Edit):
    STYLE = "Aura N&B"
    MAX_S = 15.0
    TEMPS_MIN = 2
    SOUS_VOIX_DB = -8
    DEBUT_DB = -8
    PASSE_BAS = False
    FONDU_S = 0.6

    def lignes(self, pl):
        """Lignes de sous-titres du plan : mots (MOT, temps timeline, couleur), taille, centre y, groupe."""
        rouge = set(self.e.get("rouge", [])); out = []; groupe = -1; prev = None
        for b in pl.get("textes", []):
            i0, i1 = b["mots"]
            mots = [(self.mots[i][0], self.mots[i][1], ROUGE if i in rouge else BLANC) for i in range(i0, i1)]
            txt = " ".join(m for m, _, _ in mots)
            if b.get("nouvelle") or prev is None: groupe += 1
            if b.get("y") is None and prev is not None and prev["groupe"] == groupe:
                size = min(ajuste(txt, TXT_W, prev["size"]), prev["size"]); yc = prev["yc"] + prev["size"] * 0.5 + 34 + size * 0.5
            else:
                size = ajuste(txt, TXT_W, b.get("h", 124)); yc = b.get("y", 1170)
            prev = dict(mots=mots, size=size, yc=yc, groupe=groupe); out.append(prev)
        return out

    def verifier_style(self):
        plans = self.e["plans"]
        if plans[0]["type"] != "plan": raise Erreur("on commence sur l'image (plus d'écran noir « aura », Luca 30/10)")
        for pl in plans:
            if pl["type"] not in ("plan", "carton"): raise Erreur(f"{pl['id']} : type {pl['type']} (plan ou carton)")
            if pl["type"] == "plan":
                if not (pl.get("visage") or pl.get("fixe")) or not pl.get("vh"): raise Erreur(f"{pl['id']} : visage ou fixe, et vh")
                if not 30 <= pl.get("ralenti", 100) <= 100: raise Erreur(f"{pl['id']} : ralenti entre 30 et 100 %")
            for li in self.lignes(pl):
                if li["yc"] - li["size"] / 2 < YMIN or li["yc"] + li["size"] / 2 > YMAX:
                    raise Erreur(f"{pl['id']} : sous-titre hors de la zone sûre TikTok (y {YMIN:.0f}-{YMAX:.0f})")

    def texte(self, lignes, t):
        """Calque des sous-titres au temps timeline t (groupe en cours, lignes recentrées sur leurs mots visibles)."""
        debuts = [li["mots"][0][1] for li in lignes]
        g = max([li["groupe"] for li, d in zip(lignes, debuts) if t >= d], default=0)
        items = []
        for li in lignes:
            if li["groupe"] != g: continue
            vis = [m for m in li["mots"] if t >= m[1]]
            if not vis: continue
            f = police(li["size"]); x = (W - f.getlength(" ".join(m for m, _, _ in vis))) / 2
            for m, tm, col in vis:
                items.append(dict(w=m, t=tm, col=col, size=li["size"], x=x, yc=li["yc"])); x += f.getlength(m + " ")
        if not items: return None
        der = max(items, key=lambda it: it["t"]); items.remove(der); items.append(der)
        e = ease_out(min((t - der["t"]) * FPS / 3.0, 1.0))                 # entrée 3 images, sans rebond
        return dessiner(items, 1.12 - 0.12 * e, min(1.0, 0.35 + e))

    def carton(self, pl):
        """Fond noir, lignes Arial Black blanches avec halo, la dernière en rouge, une ligne toutes les 0,45 s."""
        lignes = pl["lignes"]; tailles = [ajuste(l, TXT_W, 200) for l in lignes]
        y = H / 2 - 80 - (sum(tailles) + 30 * (len(lignes) - 1)) / 2; pos = []
        for s in tailles: pos.append(y + s / 2); y += s + 30
        frames = []
        for i in range(pl["n"]):
            items = [dict(w=l, t=0, col=ROUGE if k == len(lignes) - 1 and len(lignes) > 1 else BLANC, size=s, x=(W - police(s).getlength(l)) / 2, yc=yc)
                     for k, (l, s, yc) in enumerate(zip(lignes, tailles, pos)) if i >= fr(k * 0.45)]
            img = np.full((H, W, 3), 0.012, np.float32)
            if items:
                k = (i - fr((len(items) - 1) * 0.45)) / 3.0
                lay = dessiner(items, 1.12 - 0.12 * ease_out(min(k, 1.0)), min(1.0, 0.35 + ease_out(min(k, 1.0))))
                img = over_rgba(img, lay); img = np.clip(img + gblur(img, 22) * 0.5, 0, 1)
            if i >= pl["n"] - FONDU: img = img * (pl["n"] - i) / FONDU
            frames.append(img)
        return frames

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]
        if pl["type"] == "carton":
            write_mov(self.carton(pl), self.out / pl["clip"]); print(f"  {pl['id']:7} {n:3} im  carton"); return
        raw, views = self.cadrer(pl, haut=0.12, suivi=True); v = pl.get("ralenti", 100)
        lignes = self.lignes(pl); frames = []
        for i, (img, (cx, cy, vh)) in enumerate(zip(raw, views)):
            g = grade(crop_916(img, cx, cy, vh), pl.get("blanc", 0.87), np.random.default_rng(skey(pl["id"]) * 1000 + i))
            if lignes:
                calque = self.texte(lignes, (a + i) / FPS)
                if calque is not None: g = over_rgba(g, calque)
            if pl.get("effet") == "whip" and i < 3: g = motion_blur(g, 0, [220, 90, 25][i], steps=16)
            if a == self.DROPF and i < 8:                                    # flash lumineux au drop
                k = (1 - i / 8) ** 2; g = np.clip(g + k * 0.55 + gblur(g, 25) * k * 0.6, 0, 1)
            if dernier and i >= n - FONDU: g = g * (n - i) / FONDU
            frames.append(g)
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:7} {n:3} im  vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}"
              + (f"  ralenti {v} %" if v < 100 else ""))


if __name__ == "__main__":
    socle.lancer(Aura, sys.argv[1:], __doc__)
