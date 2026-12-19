#!/usr/bin/env python3
"""Générateur du style aura mots power : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (W1-W4, inspi .magafx ; modèle lot9 W3 Delogu) : avant le drop, le plan synchro où la figure dit sa phrase,
recadré de plus en plus serré sur des frappes, phrase mot à mot (Arial Black blanc, contour + ombre, mots-clés rouges, jamais de
guillemets) ; au drop, flash lumineux puis montage N&B contrasté + grain coupé sur les frappes, entrée en fouetté horizontal ;
mots power en grand (Arial Black abîmée blanche, centrée) : morceaux de la phrase entendue, dans l'ordre, 3 à 5 mots, un groupe
à l'écran à la fois, posé sur la frappe de coupe, pouvant tenir plusieurs plans ; dernier plan sans mot, fondu au noir.
Pas de carton nominatif sauf Mélenchon (JEAN-LUC / MÉLENCHON / 2027 en mots power sur le dernier plan). 15 s max.

Usage : python motspower.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=longA,papier]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> (ralentis déjà interpolés) puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  mots écrits comme à l'écran (majuscules, ponctuation de la phrase, apostrophe ’) ; rouge [i…] : mots-clés rouges ;
  textes [{mots: [i0, i1], lignes [nb de mots par ligne…], y (centre de la 1re ligne, défaut 1150), h (taille, défaut 100)}]
    au niveau de l'edit : la phrase en cartons, mot à mot, de son premier mot au carton suivant ou au drop ;
  power [{lignes [texte, …], plans [id, …]}] : mots power, posés sur la 1re image du premier plan, tenus jusqu'à la fin du dernier ;
  sources {CLE: {…, zone [x0,y0,x1,y1]}} : partie utilisable de l'image en 1920×1080 (une source 1280×720 est agrandie :
    coordonnées × 1,5), sans logo ni voisin ;
  plans, chacun : id, type (plan), fin, pourquoi, src, t (« synchro » ou temps source), visage [x,y] ou fixe [x,y], vh,
    zoom [début, fin] (défaut [1, 1.03]), dx, haut (défaut 0.16), ralenti, zone, effet (cut | whip ; le plan du drop a d'office
    un flash), flou_texte (true : textes du décor floutés), blanc (blanc max, défaut 0.93) ;
    lignes [texte, …] sur le dernier plan : carton de fin en mots power (Mélenchon).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools
import socle
from socle import Edit, Erreur, W, H, FPS, skey, write_mov, crop_916, flouter_textes
import numpy as np, cv2
from PIL import Image, ImageDraw
from aura import police, ajuste, dessiner, over_rgba, ROUGE, BLANC    # aura.py règle aussi framing (tête entière, marge 4 %)
from fx import gblur, motion_blur, vignette, ease_out

TXT_W = 640
FONDU = 14                                     # images de fondu au noir à la fin


# ---------------- image ----------------
def nb(bgr, rng, blanc=0.93):
    """N&B contrasté (W2) : courbe en S douce, halo des hautes lumières, vignette, grain."""
    g = (0.114 * bgr[..., 0] + 0.587 * bgr[..., 1] + 0.299 * bgr[..., 2])
    g = np.clip((g - 0.03) / 0.94, 0, 1) ** 0.9
    g = 0.55 * g + 0.45 * (g * g * (3 - 2 * g))
    small = cv2.resize(g, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
    g = g + cv2.resize(cv2.GaussianBlur(np.clip(small - 0.72, 0, None) * 1.5, (0, 0), 9), (W, H)) * 0.22
    g = vignette(g[..., None], 0.32, 2.4)[..., 0]
    g = 0.02 + np.clip(g, 0, 1) * (blanc - 0.02)
    g = g + cv2.resize(rng.normal(0, 1, (H // 2, W // 2)).astype(np.float32), (W, H)) * 0.028
    return np.repeat(np.clip(g, 0, 1)[..., None], 3, 2)


# ---------------- mots power : capitales, Arial Black abîmée (trous, usure, bord rugueux), centrée ----------------
@functools.lru_cache(None)
def calque_power(lignes, yc=0.58, maxw=680):
    size = min(ajuste(l, maxw, 300 if len(lignes) == 1 else 170) for l in lignes); f = police(size)
    im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im); gap = size * 0.12
    boxes = [d.textbbox((0, 0), l, font=f) for l in lignes]
    y = H * yc - (sum(b[3] - b[1] for b in boxes) + gap * (len(lignes) - 1)) / 2
    for l, (x0, y0, x1, y1) in zip(lignes, boxes):
        d.text(((W - (x1 - x0)) / 2 - x0, y - y0), l, font=f, fill=255); y += (y1 - y0) + gap
    a = np.asarray(im).astype(np.float32) / 255
    rng = np.random.default_rng(sum(map(ord, "\n".join(lignes))))
    n1 = cv2.GaussianBlur(rng.random((H, W)).astype(np.float32), (0, 0), 2.2)
    n2 = cv2.resize(cv2.GaussianBlur(rng.random((H // 8, W // 8)).astype(np.float32), (0, 0), 1.5), (W, H))
    trous = np.clip((n1 - 0.535) * 30, 0, 1); usure = np.clip((n2 - 0.56) * 6, 0, 0.55)
    bord = np.clip((cv2.GaussianBlur(a, (0, 0), 3.0) + (n1 - 0.5) * 0.9 - 0.45) * 6, 0, 1)
    return np.clip(a * bord * (1 - trous) * (1 - usure), 0, 1), np.clip(cv2.GaussianBlur(a, (0, 0), 14) * 1.1, 0, 0.85)

def poser_power(img, lignes, i, couleur=(1.0, 1.0, 1.0), yc=0.58):
    """Entrée sèche en 3 images (110 % -> 100 %)."""
    alpha, sh = calque_power(lignes, yc)
    e = ease_out(min((i + 1) / 3.0, 1.0)); s = 1.10 - 0.10 * e
    if s != 1.0:
        M = cv2.getRotationMatrix2D((W / 2, H * yc), 0, s); alpha = cv2.warpAffine(alpha, M, (W, H)); sh = cv2.warpAffine(sh, M, (W, H))
    img = img * (1 - sh[..., None] * e)
    return img * (1 - alpha[..., None] * e) + np.array(couleur, np.float32) * alpha[..., None] * e


# ---------------- l'edit ----------------
class MotsPower(Edit):
    STYLE = "Aura mots power"
    MAX_S = 15.0
    SOUS_VOIX_DB = -9
    DEBUT_DB = -9
    PASSE_BAS_HZ = 500
    FONDU_S = 0.4

    def preparer(self):
        """Cartons de la phrase et mots power par plan (après le calage des coupes, avant les vérifications)."""
        rouge = set(self.e.get("rouge", [])); self.cartes = []
        for b in self.e.get("textes", []):
            i0, i1 = b["mots"]; k = i0; lignes = []; prev = None
            for nbm in b.get("lignes", [i1 - i0]):
                mots = [(self.mots[j][0], self.mots[j][1], ROUGE if j in rouge else BLANC) for j in range(k, k + nbm)]; k += nbm
                txt = " ".join(m for m, _, _ in mots)
                if prev is None: size = ajuste(txt, TXT_W, b.get("h", 100)); yc = b.get("y", 1150)
                else: size = ajuste(txt, TXT_W, 100); yc = prev[1] + prev[0] * 0.5 + 26 + size * 0.5   # chaque ligne à sa taille
                lignes.append(dict(mots=mots, size=size, yc=yc)); prev = (size, yc)
            self.cartes.append(dict(lignes=lignes, t0=self.mots[i0][1]))
        for c, d in zip(self.cartes, self.cartes[1:] + [None]): c["t1"] = d["t0"] if d else self.DROP
        self.power = {}
        for p in self.e.get("power", []):
            a = next(pl["a"] for pl in self.e["plans"] if pl["id"] == p["plans"][0])
            for pid in p["plans"]: self.power[pid] = (tuple(p["lignes"]), a)
        last = self.e["plans"][-1]
        if last.get("lignes"): self.power[last["id"]] = (tuple(l for t in last["lignes"] for l in (t.split() if " " in t and len(t) > 12 else [t])), last["a"])

    def verifier_style(self):
        self.preparer(); ids = [pl["id"] for pl in self.e["plans"]]
        for pl in self.e["plans"]:
            if pl["type"] != "plan": raise Erreur(f"{pl['id']} : type plan seulement")
            if not (pl.get("visage") or pl.get("fixe")): raise Erreur(f"{pl['id']} : visage ou fixe")
            if pl.get("textes"): raise Erreur(f"{pl['id']} : mots power : textes au niveau de l'edit, pas du plan")
        vus = []
        for p in self.e.get("power", []):
            if any(pid not in ids for pid in p["plans"]): raise Erreur(f"power {p['lignes']} : plan inconnu")
            idx = [ids.index(pid) for pid in p["plans"]]
            if idx != list(range(idx[0], idx[0] + len(idx))): raise Erreur(f"power {p['lignes']} : plans qui se suivent")
            if self.e["plans"][idx[0]]["a"] < self.DROPF: raise Erreur(f"power {p['lignes']} : après le drop seulement")
            vus += p["plans"]
        if len(vus) != len(set(vus)): raise Erreur("power : un seul groupe de mots à l'écran à la fois")
        if ids[-1] in vus and not self.e["plans"][-1].get("lignes"): raise Erreur("le dernier plan reste sans mot power")
        for c in self.cartes:
            for li in c["lignes"]:
                if li["yc"] + li["size"] / 2 > 0.75 * H: raise Erreur("phrase sous la zone sûre TikTok (bas <= 1440) : baisser y ou h")

    def phrase(self, t):
        """Carton en cours au temps t, lignes recentrées sur leurs mots visibles, le dernier mot arrivé entre en 3 images."""
        cur = [c for c in self.cartes if c["t0"] - 1e-3 <= t < c["t1"]]
        if not cur: return None
        items = []
        for li in cur[0]["lignes"]:
            vis = [m for m in li["mots"] if t >= m[1]]
            if not vis: continue
            f = police(li["size"]); x = (W - f.getlength(" ".join(m for m, _, _ in vis))) / 2
            for m, tm, col in vis: items.append(dict(w=m, t=tm, col=col, size=li["size"], x=x, yc=li["yc"])); x += f.getlength(m + " ")
        der = max(items, key=lambda it: it["t"]); items.remove(der); items.append(der)
        e = ease_out(min((t - der["t"]) * FPS / 3.0, 1.0))
        return dessiner(items, 1.12 - 0.12 * e, min(1.0, 0.35 + e))

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]; frames = []
        raw, views = self.cadrer(pl, haut=0.16)
        base = [nb(crop_916(raw[i], *views[i]), np.random.default_rng(skey(pl["id"]) * 1000 + i), pl.get("blanc", 0.93)) for i in range(n)]
        if pl.get("flou_texte"): base = flouter_textes(base, pl["id"])
        power = self.power.get(pl["id"])
        for i, g in enumerate(base):
            t = (a + i) / FPS
            if a < self.DROPF:
                tx = self.phrase(t)
                if tx is not None: g = over_rgba(g, tx)
            if power:
                lignes, a0 = power
                g = self.carton_fin(g, lignes, i) if dernier and pl.get("lignes") else poser_power(g, lignes, a + i - a0)
            if pl.get("effet") == "whip" and i < 3: g = motion_blur(g, [220, 90, 25][i], 0, steps=16)
            if a == self.DROPF and i < 8:                                     # flash lumineux sur le drop
                k = (1 - i / 8) ** 2; g = np.clip(g + k * 0.6 + gblur(g, 25) * k * 0.6, 0, 1)
            if dernier and i >= n - FONDU: g = g * ((n - 1 - i) / FONDU) ** 1.5
            frames.append(g)
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:7} {n:3} im  vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}")

    def carton_fin(self, g, lignes, i):
        """Carton Mélenchon en mots power : lignes blanches, la dernière (2027) en rouge, entrée sur la 1re image du plan."""
        blancs, rouge = lignes[:-1], lignes[-1:]
        g = poser_power(g, blancs, i, yc=0.50)
        return poser_power(g, rouge, i, (ROUGE[2] / 255, ROUGE[1] / 255, ROUGE[0] / 255), yc=0.66)


if __name__ == "__main__":
    socle.lancer(MotsPower, sys.argv[1:], __doc__)
