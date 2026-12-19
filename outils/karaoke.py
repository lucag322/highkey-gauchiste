#!/usr/bin/env python3
"""Générateur du style karaoké discours : un edit = un fichier edit.json, plus de script par edit.

Recette de référence (K1-K5, recette editsofourtimes ; modèle lot9 K5 Bompard) : la phrase découpée en fragments, un plan par
fragment (ouverture synchro sur la figure, puis des images qui montrent ce qu'elle dit, retour synchro), coupe sur la frappe juste
avant le premier mot du fragment ; sous-titres jaunes #FFD700 Avenir Next Heavy Italic en bas au centre, mot à mot (le fragment
est posé d'avance, ses mots s'allument quand ils sont dits), contour sombre net et ombre douce, jamais de guillemets ; couleur
douce, légèrement chaude, vignette, grain ; musique baissée sous la voix puis qui remonte ; au drop, rafale sans texte toutes les
deux grosses caisses, puis un document d'époque plein écran (graphique ou titre de JT) et fondu au noir. 20 s max.
Mélenchon : carton final « JEAN-LUC MÉLENCHON » / « 2027 ».

Usage : python karaoke.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=O1,DOC]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json,
son.json ; preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> (ralentis déjà interpolés) puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  style (« Karaoké discours », défaut) ;
  mots écrits comme dans les sous-titres (casse normale, apostrophe ’, sans ponctuation) ;
  textes [{mots: [i0, i1]}] au niveau de l'edit : un fragment de la phrase, visible de son premier mot (50 ms avant, jamais avant
    la coupe) au fragment suivant ou au drop ;
  sources {CLE: {…, zone}} : coordonnées en 1920×1080 (une source 720p est agrandie : × 1,5), sans logo ni bandeau ;
  plans, chacun : id, type (plan | document | carton), fin, pourquoi ;
    plan : src, t (« synchro » ou temps source), visage [x,y], fixe [x,y] ou auto (true : centre qui ne coupe aucun visage), vh,
      zoom [début, fin] (défaut [1, 1.04]), dx, haut (défaut 0.16), ralenti, zone ;
    document : src, t (image tenue), boite [x0,y0,x1,y1] (le graphique, sans logo ni « DIRECT »), titre [x0,y0,x1,y1] (le titre du
      bandeau, facultatif) : le graphique à 64 % de la largeur sur lui-même flou et assombri, titre dessous ;
    carton : lignes [texte, …] sur noir (dernière ligne jaune).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools, itertools
import socle
from socle import Edit, Erreur, W, H, FPS, write_mov, crop_916
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from fx import gblur, over, vignette, grain

F_TEXTE = ("/System/Library/Fonts/Avenir Next.ttc", 9)        # Avenir Next Heavy Italic
JAUNE = np.array([0, 215, 255], np.float32) / 255              # #FFD700 en BGR
EM_MAX, LARGEUR, Y_BAS = 150, 0.60, 0.715                     # zone sûre TikTok : bloc <= 60 % de large, bas du bloc à 0,715
FONDU = 9                                                     # images de fondu au noir à la fin (0,3 s)


# ---------------- sous-titres ----------------
@functools.lru_cache(None)
def police(px): return ImageFont.truetype(F_TEXTE[0], int(round(px)), index=F_TEXTE[1])

@functools.lru_cache(None)
def calque(mots, nv):
    """Fragment posé d'avance (1 à 3 lignes équilibrées, pas de saut quand les mots arrivent), ses nv premiers mots allumés."""
    f100 = police(100); sp = f100.getlength(" ") / 100
    wl = lambda ws: sum(f100.getlength(w) / 100 for w in ws) + sp * (len(ws) - 1)
    lignes = [list(mots)]
    if len(mots) > 1 and LARGEUR * W / wl(mots) < 125:
        k = min(range(1, len(mots)), key=lambda k: max(wl(mots[:k]), wl(mots[k:])))
        lignes = [list(mots[:k]), list(mots[k:])]
        if len(mots) > 2 and LARGEUR * W / max(wl(l) for l in lignes) < 110:
            lignes = min(([list(mots[:a]), list(mots[a:b]), list(mots[b:])] for a, b in itertools.combinations(range(1, len(mots)), 2)),
                         key=lambda ls: max(wl(l) for l in ls))
    em = min(EM_MAX, min(LARGEUR * W / wl(l) for l in lignes)); f = police(em)
    cap = f.getbbox("H"); lh = em * 1.10; desc = f.getbbox("pgq")[3] - cap[3]; st = max(3, int(round(em * 0.075)))
    m = Image.new("L", (W, H), 0); ms = Image.new("L", (W, H), 0); dr = ImageDraw.Draw(m); ds = ImageDraw.Draw(ms); idx = 0
    for li, l in enumerate(lignes):
        y = Y_BAS * H - cap[3] - max(desc, 0) - st - (len(lignes) - 1 - li) * lh; x = W / 2 - em * wl(l) / 2
        for w in l:
            if idx < nv: ds.text((x, y), w, font=f, fill=255, stroke_width=st, stroke_fill=255); dr.text((x, y), w, font=f, fill=255)
            x += f.getlength(w) + f.getlength(" "); idx += 1
    a = np.asarray(m, np.float32) / 255; o = np.asarray(ms, np.float32) / 255
    return a, np.clip(gblur(o, 12) * 1.5, 0, 1) * 0.55, np.clip(gblur(o, 1.0), 0, 1) * 0.92

def poser(img, mots, nv, couleur=JAUNE):
    a, s1, s2 = calque(mots, nv); z = np.zeros(3, np.float32)
    return over(over(over(img, z, s1), z, s2), couleur, a)


# ---------------- image ----------------
VIG = vignette(np.ones((H, W, 3), np.float32), 0.32)
def couleur(img):
    """Contraste doux, couleurs à peine baissées, chaud léger, vignette, grain."""
    img = 0.78 * img + 0.22 * img * img * (3 - 2 * img)
    y = img @ np.array([0.114, 0.587, 0.299], np.float32)
    img = (y[..., None] + 0.95 * (img - y[..., None])) * np.array([0.97, 1.0, 1.03], np.float32)
    return grain(img * VIG, 0.018)


# ---------------- l'edit ----------------
class Karaoke(Edit):
    MAX_S = 20.0
    SOUS_VOIX_DB = -13
    DEBUT_DB = 0
    PASSE_BAS = False
    FONDU_S = 0.3

    def preparer(self):
        self.STYLE = self.e.get("style", "Karaoké discours")
        debuts = [pl["a"] / FPS for pl in self.e["plans"]]
        self.frags = []
        for b in self.e.get("textes", []):
            i0, i1 = b["mots"]; w0 = self.mots[i0][1]
            coupe = max(d for d in debuts if d <= w0 + 1e-6)
            self.frags.append(dict(mots=tuple(m for m, _ in self.mots[i0:i1]), temps=[t for _, t in self.mots[i0:i1]], t0=max(coupe, w0 - 0.05)))
        for c, d in zip(self.frags, self.frags[1:] + [None]): c["t1"] = d["t0"] if d else self.DROP

    def verifier_style(self):
        self.preparer()
        for pl in self.e["plans"]:
            if pl["type"] not in ("plan", "document", "carton"): raise Erreur(f"{pl['id']} : type {pl['type']} (plan, document ou carton)")
            if pl["type"] == "plan" and not (pl.get("visage") or pl.get("fixe") or pl.get("auto")): raise Erreur(f"{pl['id']} : visage, fixe ou auto")
            if pl["type"] == "document" and not pl.get("boite"): raise Erreur(f"{pl['id']} : boite du graphique")
            if pl.get("textes"): raise Erreur(f"{pl['id']} : karaoké : textes au niveau de l'edit, pas du plan")

    def document(self, pl):
        """Graphique tenu, à 64 % de la largeur, centre à 40 % de la hauteur, titre dessous, sur lui-même flou et assombri ; poussée 1,00 -> 1,03."""
        fr = self.images(pl["src"], pl["t"], 1)[0]
        x0, y0, x1, y1 = pl["boite"]; boite = fr[y0:y1, x0:x1]; titre = None
        if pl.get("titre"): tx0, ty0, tx1, ty1 = pl["titre"]; titre = fr[ty0:ty1, tx0:tx1]
        fv = cv2.resize(boite, (int(H * (x1 - x0) / (y1 - y0)), H), interpolation=cv2.INTER_AREA); xo = (fv.shape[1] - W) // 2
        fond = np.ascontiguousarray(gblur(fv[:, xo:xo + W], 70) * 0.35); n = pl["n"]; out = []
        for k in range(n):
            sc = 0.64 * W / (x1 - x0) * (1.0 + 0.03 * k / max(n - 1, 1)); bw, bh = int(round((x1 - x0) * sc)), int(round((y1 - y0) * sc))
            img = fond.copy(); xa, ya = W // 2 - bw // 2, int(0.40 * H) - bh // 2
            img[ya:ya + bh, xa:xa + bw] = cv2.resize(boite, (bw, bh), interpolation=cv2.INTER_CUBIC)
            if titre is not None:
                tw, th = int(round(titre.shape[1] * sc * 0.97)), int(round(titre.shape[0] * sc * 0.97)); ty = ya + bh + int(0.025 * H)
                img[ty:ty + th, W // 2 - tw // 2:W // 2 - tw // 2 + tw] = cv2.resize(titre, (tw, th), interpolation=cv2.INTER_CUBIC)
            out.append(grain(img, 0.012))
        return out

    def rendre(self, pl):
        n, a = pl["n"], pl["a"]; dernier = pl is self.e["plans"][-1]
        if pl["type"] == "document":
            frames = self.document(pl); info = "document"
        elif pl["type"] == "carton":
            mots = tuple(" ".join(pl["lignes"]).split()); fins = np.cumsum([len(l.split()) for l in pl["lignes"]])   # une ligne toutes les 0,45 s
            frames = [poser(np.zeros((H, W, 3), np.float32) + 0.012, mots, int(fins[min(int(i / FPS / 0.45), len(fins) - 1)])) for i in range(n)]
            info = "carton"
        else:
            pl.setdefault("zoom", [1.0, 1.04]); raw, views = self.cadrer(pl, haut=0.16); frames = []
            for i in range(n):
                t = (a + i) / FPS; img = couleur(crop_916(raw[i], *views[i]))
                for c in self.frags:
                    if c["t0"] <= t < c["t1"]: img = poser(img, c["mots"], max(1, sum(1 for tm in c["temps"] if tm <= t + 0.02))); break
                frames.append(img)
            info = f"vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} -> h{views[-1][2]:.0f}"
        if dernier: frames = [f * min(1.0, (n - i) / FONDU) for i, f in enumerate(frames)]
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:5} {n:3} im  {info}")


if __name__ == "__main__":
    socle.lancer(Karaoke, sys.argv[1:], __doc__)
