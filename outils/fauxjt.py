#!/usr/bin/env python3
"""Générateur du style « faux JT + sondage » : un edit = un fichier edit.json (même principe que phonk.py, ransom.py, motseul.py…).

Recette (réf @.k8lzx « AOC 2028 », fiche inspis/2026-12-12 k8lzx - faux JT sondage.md ; finition « un mot par temps » de motseul.py) :
1. studio (0 → drop, ≤ 5 s) : plateau de JT stylisé fabriqué par code (dégradé bleu nuit, lamelles, piliers LED, bureau, grand écran mural
   en perspective, SANS présentateur ni nom de chaîne) ; la figure parle sur l'écran, sous-titres serif mot à mot ; la caméra pousse dans
   l'écran et atterrit plein cadre sur le drop (le contenu de l'écran passe de la vidéo au graphique juste avant) ;
2. graphique : le graphique de sondage plein cadre, fond sombre (portraits, barres qui montent sur les frappes, pourcentages qui montent
   jusqu'à la valeur EXACTE de l'institut, source + date + échantillon en petit) ; la figure en rouge, les autres estompées, variation ;
3. rafale de plans réels de la figure (une idée par coupe, sur les demi-temps) et la SUITE de la phrase en SERIF GÉANT (blanc, mot-clé rouge), un groupe par plan ;
4. fin : carton « NOM » + année posé sur le dernier plan (serif + chiffres condensés), fondu au noir.
Bandeaux génériques (onglet rouge « DÉCISION 2027 », puce « GRAPHIQUE DE SONDAGE », bandeau blanc) sur le studio et le graphique seulement.
Une seule famille typographique : Didot Bold (serif) pour les noms et les mots, DIN Condensed pour les chiffres et le bandeau.
Aucun chiffre inventé : tout vient de edit.json > sondage (publié par l'institut). Aucune voix IA, aucun deepfake, aucun logo de chaîne.

Usage : python fauxjt.py <lotN/_claude/gen/<id>/edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=S1,G1]
        (sans étape : plans, audio, plan, apercu). Python : ~/.claude/_desactive-2026-11-12/skills/resolve-studio-editor/.venv/bin/python
Sorties dans le dossier de edit.json : out/<id>_<plan>.mov (ProRes 1080×1920), out/<id>-mix.wav, plan-<id>.json, son.json ;
preview/apercu-<id>.mp4 + planche.jpg. HD : hd.py <id> <lotN> puis finir_hd.sh.

edit.json : partie commune décrite dans socle.py (id, lot, figure, sources, voix, mots, son, plans), plus :
  rouge [i…] : mots-clés des sous-titres en rouge ; son.frappes (frappes mesurées) ou son.bpm ;
  sondage {
    institut, titre (« PRÉSIDENTIELLE 2027 »), sous_titre (« INTENTIONS DE VOTE · 1ER TOUR »),
    sources [lignes de source, ≥ 28 px : institut, dates de terrain, échantillon, hypothèse], url (page de l'institut),
    candidats [{nom (écran), pct (nombre publié), photo (chemin depuis la racine), tete [cx, cy, côté] (fractions de l'image)}…]
      dans l'ordre du classement publié, mise_en_avant (indice du candidat mis en valeur), variation (« +1,5 PT », facultatif),
    bandeau {onglet (« DÉCISION 2027 »), texte (bandeau blanc), puce (« GRAPHIQUE DE SONDAGE »)} }
  plans, chacun : id, type, fin, pourquoi, et selon le type :
    studio    : src, t (« synchro »), visage [x,y], zone, textes [{mots}] (sous-titres de la voix) ; fin « drop » ;
    graphique : mode « rafale » (une barre par demi-temps, poussée sur chaque barre) puis « punch » (poussée sur la ligne de la figure, flash) ;
    tir       : src, t, visage [x,y] ou fixe [x,y], zone, zoom [1, 1.22], sens (±1 : fouetté) : plan de rafale en couleur, ≤ 1 s ;
    mot       : src, t, visage [x,y], zone, zoom, mots [[mot, "rouge"|"blanc"], …] (un groupe, lignes empilées au besoin) : la SUITE de la phrase
                (edit.suite), jamais un mot déjà sous-titré ;
    fin       : src, t, visage [x,y], zone, lignes [nom, suite] : carton final posé sur le plan, fondu au noir.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import functools
import socle
from socle import Edit, Erreur, W, H, FPS, fr, write_mov, crop_916, HG
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from fx import gblur, grain, vignette, ease_out, ease_in, ease_io, rgb_split, zoom_blur, slices, motion_blur

F_COND = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"
SERIF = ("/System/Library/Fonts/Supplemental/Didot.ttc", 2)             # Didot Bold
ROUGE, NAVY, BLEU, GRIS = (228, 0, 43), (8, 37, 142), (62, 110, 214), (246, 245, 248)
ROUGE_MOT = (244, 12, 52)                       # rouge de l'accent un peu plus vif pour les mots sur fond noir
BLANC = (250, 250, 250)
XL, XR = int(0.17 * W), int(0.83 * W)            # bornes des textes (zone sûre TikTok)
YT, YB = int(0.12 * H), int(0.75 * H)
MIN_PX = 28                                       # petit texte lisible sur téléphone (1080 de large)
LARGEUR = 0.62                                    # mot ou bloc ≤ 62 % de la largeur (66 % avec la pop)
def serif(px): return _police(SERIF[0], px, SERIF[1])
def cond(px): return _police(F_COND, px, 0)
@functools.lru_cache(None)
def _police(path, px, idx): return ImageFont.truetype(path, max(8, int(round(px))), index=idx)
def bgr(c): return np.array([c[2], c[1], c[0]], np.float32) / 255
def pct_txt(p): return (("%g" % p).replace(".", ",")) + " %"       # tel que publié : 9 %, 19,5 %

# géométrie de l'écran mural (px du cadre de départ) et du cadre final
Q0 = np.float32([(235, 330), (795, 380), (795, 1330), (235, 1360)])
PLEIN = np.float32([(0, 0), (W, 0), (W, H), (0, H)])
CANVAS = np.float32([(0, 0), (W, 0), (W, H), (0, H)])


# ---------------- plateau (fabriqué par code) ----------------
def construire_plateau():
    """Plateau 2× (BGR uint8) : nuit bleue, lamelles, ville, piliers LED, écran mural (lueur) en Q0, sol brillant, bureau. Sans présentateur."""
    S = 2; w, h = W * S, H * S; rng = np.random.default_rng(12)
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    stops = [(0.0, (0.01, 0.02, 0.09)), (0.42, (0.03, 0.10, 0.36)), (0.72, (0.02, 0.07, 0.24)), (1.0, (0.01, 0.02, 0.08))]
    img = np.zeros((h, w, 3), np.float32)
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        m = ((y >= a) & (y <= b)); t = np.clip((y - a) / (b - a), 0, 1)
        img += m * (np.array(ca, np.float32) * (1 - t) + np.array(cb, np.float32) * t)
    img = img[..., ::-1].copy()                                          # RGB -> BGR
    lay = Image.new("RGB", (w, h), (0, 0, 0)); d = ImageDraw.Draw(lay)
    # lamelles verticales du mur du fond
    for x in range(0, W, 54):
        a = 28 + int(rng.integers(0, 22)); d.line((x * S, 60 * S, x * S, 1420 * S), fill=(a // 3, a // 2, a), width=3)
    # ville de nuit derrière la verrière (haut)
    for _ in range(260):
        x = int(rng.integers(0, W)); yy = int(rng.integers(70, 250)); ww = int(rng.integers(6, 22)); hh = int(rng.integers(8, 50))
        c = (255, 200, 120) if rng.random() < 0.55 else (150, 190, 255); k = rng.uniform(0.25, 0.8)
        d.rectangle((x * S, (yy + 40 - hh) * S, (x + ww) * S, (yy + 40) * S), fill=tuple(int(v * k * 0.36) for v in c))
    # bandes LED horizontales
    for yy, col in ((262, (70, 140, 255)), (1424, (70, 140, 255))):
        d.line((0, yy * S, w, yy * S), fill=col, width=7)
    lay_np = np.asarray(lay, np.float32)[..., ::-1] / 255
    glow = gblur(lay_np, 16) * 1.3
    img = img + lay_np * 0.9 + glow
    # piliers latéraux
    for x0, x1, s in ((0, 120, 1), (960, 1080, -1)):
        m = np.zeros((h, w), np.float32); m[:, x0 * S:x1 * S] = 1
        grad = np.linspace(0.0, 1.0, (x1 - x0) * S, dtype=np.float32)[None, :]
        if s < 0: grad = grad[:, ::-1]
        sh = np.zeros((h, w), np.float32); sh[:, x0 * S:x1 * S] = 0.06 + 0.16 * grad
        img = img * (1 - m[..., None] * 0.75) + sh[..., None] * np.array([0.9, 0.55, 0.25], np.float32)
        ed = (x1 if s > 0 else x0) * S
        led = np.zeros((h, w), np.float32); led[:, max(0, ed - 6):ed + 6] = 1
        img = img + gblur(led, 12)[..., None] * np.array([1.0, 0.6, 0.25], np.float32) * 0.9 + led[..., None] * 0.7
    # sol brillant + reflet de l'écran et du plateau
    fl = 1420 * S
    refl = img[max(0, fl - 760):fl][::-1]
    nr = refl.shape[0]; fade = np.linspace(0.55, 0.0, nr, dtype=np.float32)[:, None, None] ** 1.6
    floor = img[fl:fl + nr] * (1 - fade * 0.8) + gblur(refl, 10) * fade
    img[fl:fl + nr] = floor
    # écran mural : lueur autour de Q0 puis lunette (le contenu est posé par-dessus à chaque image)
    q = (Q0 * S).astype(np.int32)
    m = np.zeros((h, w), np.float32); cv2.fillPoly(m, [q], 1.0)
    img = img + gblur(m, 70)[..., None] * np.array([1.0, 0.62, 0.30], np.float32) * 0.55 + gblur(m, 24)[..., None] * np.array([1.0, 0.7, 0.4], np.float32) * 0.35
    cx, cy = Q0.mean(0) * S
    big = ((Q0 - Q0.mean(0)) * 1.045 + Q0.mean(0)) * S
    cv2.fillPoly(img, [big.astype(np.int32)], (0.2, 0.15, 0.1))               # lunette sombre
    cv2.polylines(img, [big.astype(np.int32)], True, (1.0, 0.62, 0.25), 5 * S // 2, cv2.LINE_AA)
    # reflet de l'écran sur le sol (après la lunette)
    # bureau (courbe, dessus bleu brillant, liseré LED blanc) : tout en bas, derrière les bandeaux et la zone TikTok
    dk = Image.new("RGB", (w, h), (0, 0, 0)); dd = ImageDraw.Draw(dk)
    dd.ellipse((-260 * S, 1452 * S, (W + 260) * S, 1760 * S), fill=(20, 90, 215))
    dd.rectangle((0, 1604 * S, w, h), fill=(10, 44, 130))
    dk = np.asarray(dk, np.float32)[..., ::-1] / 255
    mk = (dk.sum(2) > 0)[..., None].astype(np.float32)
    shade = np.linspace(1.0, 0.45, h, dtype=np.float32)[:, None, None]
    img = img * (1 - mk) + dk * mk * np.clip(shade * 1.15, 0, 1.0)
    edge = np.zeros((h, w), np.float32); cv2.ellipse(edge, ((W // 2) * S, int(1606 * S)), (int((W // 2 + 260) * S), int(154 * S)), 0, 180, 360, 1.0, 5 * S // 2, cv2.LINE_AA)
    img = img + gblur(edge, 10)[..., None] * np.array([1.0, 0.8, 0.55], np.float32) * 1.1 + edge[..., None] * 0.9
    img = np.clip(img, 0, 1)
    img = vignette(img, 0.38, 2.2)
    return (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)



VIGS = vignette(np.ones((H, W, 3), np.float32), strength=0.26, power=2.4)
def couleur(img):
    """Couleurs naturelles, un peu de punch (courbe en S légère), vignette, grain (comme phonk.py) : la vidéo sur l'écran du plateau."""
    s = img * img * (3 - 2 * img); img = img * 0.7 + s * 0.3
    g = img.mean(axis=2, keepdims=True); img = g + (img - g) * 1.05
    img = img + 0.3 * (img - gblur(img, 1.6))
    return grain(np.clip(img, 0, 1) * VIGS, 0.010)

# ---------------- image ----------------
VIG = vignette(np.ones((H, W, 3), np.float32), strength=0.62, power=2.0)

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
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    m = np.exp(-(((x / W - cx) / rx) ** 2 + ((y / H - cy) / ry) ** 2))
    return (plancher + (1 - plancher) * m)[..., None].astype(np.float32)

def sombre(img, g, rng, spot=(0.5, 0.30, 0.55, 0.40, 0.22), sat=0.8):
    """Plan réel assombri (gamma, désaturé, teinte chaude à peine, projecteur sur la figure, vignette forte, grain) : fond des mots géants."""
    img = np.clip(img, 0, 1) ** g
    y = (img @ np.array([0.114, 0.587, 0.299], np.float32))[..., None]
    img = (y + sat * (img - y)) * np.array([0.92, 0.97, 1.04], np.float32)
    img = img * projecteur(*spot)
    return np.clip(img * VIG + rng.normal(0, 0.012, (H, W, 1)).astype(np.float32), 0, 1)

def disposer(mots, em_max, largeur=LARGEUR * W, maxl=3):
    """Répartit les mots en 1 à 3 lignes (serif) : le plus grand corps qui tient dans `largeur`. -> (lignes d'indices, em)."""
    n = len(mots); best = None
    def larg(idx, em): f = serif(em); return sum(f.getlength(mots[i]) for i in idx) + f.getlength(" ") * (len(idx) - 1)
    for nl in range(1, min(maxl, n) + 1):
        import itertools
        for cuts in itertools.combinations(range(1, n), nl - 1):
            b = (0,) + cuts + (n,); lignes = [list(range(b[i], b[i + 1])) for i in range(nl)]
            wmax = max(larg(l, 100) for l in lignes); em = min(em_max, 100 * largeur / wmax) * (1.0 if nl == 1 else 0.93 if nl == 2 else 0.86)
            if best is None or em > best[1] + 1e-6: best = (lignes, em)
    return best

def poser(img, mots, couleurs, yc, age, em_max=230, pop=0.06, plein=False, maxl=3):
    """Mots en serif géant, centrés sur (W/2, yc), lignes empilées ; couleurs[i] = (r, g, b) ; entrée : pop 106 % -> 100 % en 4 images."""
    lignes, em = disposer(mots, em_max, maxl=maxl); f = serif(em); lh = em * 1.02
    lay = Image.new("L", (W, H), 0); d = ImageDraw.Draw(lay); col = np.zeros((H, W, 3), np.float32); cap = d.textbbox((0, 0), "H", font=f)
    y0 = yc - lh * (len(lignes) - 1) / 2
    for li, idx in enumerate(lignes):
        sp = f.getlength(" "); tot = sum(f.getlength(mots[i]) for i in idx) + sp * (len(idx) - 1); x = (W - tot) / 2; yy = y0 + li * lh
        for i in idx:
            m = Image.new("L", (W, H), 0); dm = ImageDraw.Draw(m); bb = dm.textbbox((0, 0), mots[i], font=f)
            dm.text((x - bb[0], yy - (cap[3] + cap[1]) / 2), mots[i], font=f, fill=255)
            a = np.asarray(m, np.float32) / 255; col += a[..., None] * bgr(couleurs[i]); x += f.getlength(mots[i]) + sp
    alpha = np.clip(col.sum(2) > 0, 0, 1).astype(np.float32)
    ombre = np.clip(cv2.GaussianBlur(alpha, (0, 0), em * 0.14) * 1.6, 0, 1) * 0.8
    amp = pop * (1.7 if plein else 1.0); e = ease_out(min((age + 1) / 4.0, 1.0)); s = 1 + amp * (1 - e)
    if s > 1.0005:
        M = cv2.getRotationMatrix2D((W / 2, yc), 0, s)
        alpha = cv2.warpAffine(alpha, M, (W, H)); ombre = cv2.warpAffine(ombre, M, (W, H)); col = cv2.warpAffine(col, M, (W, H))
    k = min((age + 1) / 2.0, 1.0); a3 = alpha[..., None] * k
    rouge = np.clip(col[..., 2] - col[..., 0] - col[..., 1] * 0.0, 0, 1)                  # zone des mots rouges
    lueur = cv2.GaussianBlur(rouge * (col[..., 1] < 0.2), (0, 0), em * 0.10)[..., None] * bgr(ROUGE) * 0.9 * k
    return img * (1 - ombre[..., None] * k) * (1 - a3) + col * k + lueur


def portrait_rond(chemin, tete, d):
    """Portrait carré (cx, cy, côté en fractions de la largeur de l'image) -> disque RGBA de d px (anti-crénelé)."""
    im = Image.open(HG / chemin).convert("RGB"); w, h = im.size
    cx, cy, s = tete; S = int(s * w); x0 = int(cx * w - S / 2); y0 = int(cy * h - S / 2)
    x0 = max(0, min(w - S, x0)); y0 = max(0, min(h - S, y0))
    im = im.crop((x0, y0, x0 + S, y0 + S)).resize((d * 3, d * 3), Image.LANCZOS)
    m = Image.new("L", (d * 3, d * 3), 0); ImageDraw.Draw(m).ellipse((0, 0, d * 3 - 1, d * 3 - 1), fill=255)
    im.putalpha(m); return im.resize((d, d), Image.LANCZOS)

@functools.lru_cache(None)
def fond_graphique():
    """Fond sombre du graphique : dégradé bleu nuit, halo, grain léger (PIL RGB)."""
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None]; x = np.linspace(-1, 1, W, dtype=np.float32)[None, :]
    top = np.array([4, 8, 28], np.float32); mid = np.array([9, 24, 72], np.float32); bot = np.array([3, 6, 20], np.float32)
    t = np.clip(y / 0.5, 0, 1)[..., None]; t2 = np.clip((y - 0.5) / 0.5, 0, 1)[..., None]
    img = np.where(y[..., None] < 0.5, top + (mid - top) * t, mid + (bot - mid) * t2)
    img = img * (1 - 0.35 * np.clip(x ** 2, 0, 1)[..., None])
    return np.clip(img, 0, 255).astype(np.uint8)


class FauxJT(Edit):
    STYLE = "Faux JT + sondage"
    MAX_S = 15.0
    SOUS_VOIX_DB = -17
    DEBUT_DB = -40
    PASSE_BAS = True              # musique filtrée sous la voix (les paroles d'avant le drop ne couvrent pas la figure)
    FONDU_S = 0.4
    SWAP_S = 0.8                  # le contenu de l'écran passe de la vidéo au graphique ce temps avant le drop
    HIGHLIGHT_K = 40              # images après le drop où la figure est mise en valeur

    def son_brut(self, t0, dur):
        """Comme socle.Edit.son_brut, mais un début négatif (morceau posé à la timeline 0 avec son drop à 5,5 s) est complété par du silence."""
        if t0 >= 0: return super().son_brut(t0, dur)
        x = super().son_brut(0, dur + t0)
        return np.concatenate([np.zeros((int(round(-t0 * socle.SR)), 2), np.float32), x])

    def courbe_musique(self, t, vfin, fin):
        r0 = self.e["son"].get("montee", vfin - 0.2)
        return np.interp(t, [0, 0.25, r0, self.DROP - 0.03, self.DROP, fin], [self.DEBUT_DB, self.SOUS_VOIX_DB, self.SOUS_VOIX_DB, -8, 0, 0])

    def audio(self):
        """Mix du socle puis loudnorm dynamique (-14 LUFS, crête ≤ -1 dBFS après AAC) : la musique très comprimée dépasse sinon -1 dBTP."""
        super().audio()
        import subprocess
        mix = self.out / f"{self.id}-mix.wav"; tmp = self.out / f"{self.id}-mix2.wav"
        subprocess.run([socle.FF, "-v", "error", "-y", "-i", str(mix), "-af", "loudnorm=I=-14:TP=-3.6:LRA=11,aresample=48000", "-c:a", "pcm_s24le", str(tmp)], check=True)
        tmp.replace(mix); print(f"audio : loudnorm dynamique, {socle.lufs(mix):.1f} LUFS")

    # ----- règles -----
    def verifier_style(self):
        e = self.e; plans = e["plans"]; s = e.get("sondage")
        if not s: raise Erreur("sondage manquant (institut, sources, url, candidats)")
        for k in ("institut", "titre", "sous_titre", "sources", "url", "candidats", "bandeau"):
            if not s.get(k): raise Erreur(f"sondage.{k} manquant : un sondage s'affiche toujours avec son institut, sa date et sa source")
        txt = " ".join(s["sources"]).lower()
        if not any(m in txt for m in ("déc", "janv", "févr", "mars", "avr", "mai", "juin", "juil", "août", "sept", "oct", "nov")):
            raise Erreur("sondage.sources : la date de terrain doit y figurer")
        if len(s["candidats"]) != 7 or not (0 <= s.get("mise_en_avant", -1) < 7): raise Erreur("sondage.candidats : 7 portraits et mise_en_avant")
        if [c["pct"] for c in s["candidats"]] != sorted((c["pct"] for c in s["candidats"]), reverse=True):
            raise Erreur("sondage.candidats : dans l'ordre du classement publié (jamais réordonné pour flatter)")
        for c in s["candidats"]:
            if not (HG / c["photo"]).exists(): raise Erreur(f"photo introuvable : {c['photo']}")
        b = s["bandeau"]
        if "SONDAGE" not in (b["puce"] + b["texte"]).upper(): raise Erreur("le bandeau doit dire que c'est un graphique de sondage (pas une info de chaîne)")
        if any(ch.isdigit() for ch in b["onglet"] + b["puce"] + b["texte"]) or any(ch.isdigit() for ch in s["titre"] + s["sous_titre"].replace("1ER", "")):
            raise Erreur("aucun chiffre dans le bandeau ni dans le titre : un chiffre ne s'affiche qu'une fois (dans le graphique)")
        types = [pl["type"] for pl in plans]
        if types[:2] != ["studio", "graphique"] or types[-1] != "fin" or any(t not in ("studio", "graphique", "tir", "mot", "fin") for t in types):
            raise Erreur("plans : studio, graphique (rafale puis punch), des plans « tir » (sans texte), puis « fin »")
        if plans[0]["bb"] != self.DROPF: raise Erreur("le plan studio finit sur « drop » (la poussée atterrit sur le drop)")
        if self.DROP > 6.0: raise Erreur(f"drop à {self.DROP:.2f} s : 6 s au plus (la phrase est entendue en entier avant le drop)")
        for pl in plans[1:-1]:
            if pl["n"] > FPS * 1.05 and pl["type"] != "graphique": raise Erreur(f"{pl['id']} : plus d'une seconde après le drop (rafale) : couper")
        norm = lambda m: m.upper().replace("’", "'").replace("-", " ")
        dits = {norm(m) for m, _ in e["mots"]}                      # mots déjà sous-titrés avant le drop
        affiches = []
        for pl in plans:
            if pl["type"] != "graphique" and not (pl.get("visage") or pl.get("fixe") or pl.get("auto")): raise Erreur(f"{pl['id']} : visage, fixe ou auto")
            if pl["type"] == "mot":
                mots = [m for m, _ in pl["mots"]]; affiches += [w for m in mots for w in norm(m).split()]
                d = disposer([m.replace("'", "’") for m in mots], 230)
                if d[1] < 70: raise Erreur(f"{pl['id']} : mots trop longs pour rester géants ({d[1]:.0f} px) : en afficher moins")
        if any(w in dits for w in affiches): raise Erreur("un mot déjà sous-titré avant le drop se réaffiche : chaque texte n'apparaît qu'une fois")
        if len(set(affiches)) != len(affiches): raise Erreur("un mot géant se répète dans l'edit")
        if affiches:
            suite = e.get("suite")
            if not suite or " ".join(norm(suite).split()) != " ".join(affiches): raise Erreur("edit.suite : la fin de la phrase, mot à mot, dans l'ordre des mots géants")
        if e["voix"]["out"] - e["voix"]["in"] + e["voix"]["a"] > self.DROP: raise Erreur("la voix doit finir avant le drop")

    # ----- sous-titres de la voix (serif, un bloc à la fois) -----
    def blocs(self, pl):
        bs = [list(range(*b["mots"])) for b in pl.get("textes", [])]; fin = min(pl["bb"] / FPS, self.mots[-1][1] + 0.5)   # dernier bloc : 0,5 s après son mot
        return [(b, self.mots[b[0]][1], self.mots[s[0]][1] if s else fin) for b, s in zip(bs, bs[1:] + [None])]

    def sous_titres(self, img, t, blocs, yc=0.555 * H):
        act = [b for b in blocs if b[1] <= t + 1e-3 < b[2]]
        if not act: return img
        idx, t0, _ = act[-1]; rouge = set(self.e.get("rouge", []))
        mots = [self.mots[i][0].replace("'", "’") for i in idx]; cols = [ROUGE_MOT if i in rouge else BLANC for i in idx]
        return poser(img, mots, cols, yc, int(round((t - t0) * FPS)), em_max=150, maxl=2)

    # ----- bandeaux (génériques : aucune chaîne) -----
    def bandeau(self, img, f):
        """Onglet rouge + puce bleue + bandeau blanc, entrée par balayage. f = image de la timeline."""
        b = self.e["sondage"]["bandeau"]; k = (f - 4) / 10
        if k <= 0: return img
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        y_tab, y_ban, y_end = 1230, 1290, 1392
        e1 = ease_out(k); e2 = ease_out(k - 0.35)
        d.rectangle((XL, y_tab, XL + 292, y_ban), fill=ROUGE + (255,))
        d.text((XL + 146, (y_tab + y_ban) // 2 + 1), b["onglet"], font=cond(46), fill=BLANC + (255,), anchor="mm")
        d.rectangle((XL + 292, y_tab, XR, y_ban), fill=NAVY + (255,))
        d.text(((XL + 292 + XR) // 2, (y_tab + y_ban) // 2 + 1), b["puce"], font=cond(36), fill=BLANC + (255,), anchor="mm")
        d.rectangle((0, y_ban, W, y_end), fill=GRIS + (255,))
        d.rectangle((0, y_ban, XL - 22, y_end), fill=NAVY + (255,)); d.rectangle((XL - 22, y_ban, XL - 12, y_end), fill=ROUGE + (255,))
        d.text((XL, (y_ban + y_end) // 2 + 3), b["texte"], font=cond(54), fill=NAVY + (255,), anchor="lm")
        a = np.asarray(lay, np.float32) / 255
        if e1 < 1: a[:, int(XL + (W - XL) * e1):] = 0
        if e2 < 1: a[y_ban:, :] *= e2
        return img * (1 - a[..., 3:4]) + a[..., [2, 1, 0]] * a[..., 3:4]

    # ----- graphique (fond sombre, un seul serif + chiffres condensés) -----
    PAS_BARRE = 7                 # une barre toutes les 7 images = un demi-temps (130 bpm) ; elle monte en 8 images
    DUREE_BARRE = 8

    def graphique(self, k, hl=None):
        """Graphique plein cadre. k = images depuis le drop (< 0 : avant, barres à zéro). hl : mise en valeur forcée (0..1). Retourne BGR float."""
        s = self.e["sondage"]; C = s["candidats"]; mv = s["mise_en_avant"]
        if hl is None: hl = 0.0
        img = Image.fromarray(fond_graphique()); d = ImageDraw.Draw(img)
        d.text((XL, 332), s["titre"], font=serif(58), fill=BLANC, anchor="ls")
        d.text((XL, 384), s["sous_titre"], font=serif(34), fill=(140, 170, 255), anchor="ls")
        d.rectangle((XL, 402, XR, 405), fill=ROUGE)
        for i, l in enumerate(s["sources"]):
            d.text((XL, 440 + 34 * i), l, font=serif(MIN_PX), fill=(150, 165, 205), anchor="ls")
        ys = 440 + 34 * len(s["sources"]) + 14
        pitch, hmv = 92, 150
        K = (XR - XL - 130 - 150) / max(c["pct"] for c in C)           # px par point
        rows = []; y = ys
        for i, c in enumerate(C):
            hr = hmv if i == mv else pitch; rows.append((i, c, y, hr)); y += hr
        bg = np.array([9, 24, 72], np.float32)
        def mix(col, dm): return tuple(int(col[j] + (bg[j] - col[j]) * dm) for j in range(3))
        glow = None
        for i, c, yr, hr in rows:
            dim = 0.0 if i == mv else 0.55 * hl
            dia = (hr - 14) if i != mv else 104
            ph = portrait_rond(c["photo"], c["tete"], dia)
            if dim > 0: ph.putalpha(ph.getchannel("A").point(lambda v: int(v * (1 - 0.6 * dim))))
            py = yr + (hr - dia) // 2
            d.ellipse((XL - 3, py - 3, XL + dia + 2, py + dia + 2), fill=mix(ROUGE if i == mv else BLANC, dim))
            img.paste(ph, (XL, py), ph); d = ImageDraw.Draw(img)
            x0 = XL + dia + 20
            d.text((x0, yr + (52 if i == mv else 33)), c["nom"], font=serif(32 if i == mv else 30), fill=mix(BLANC, dim), anchor="ls")
            bh = 58 if i == mv else 38; by = yr + (62 if i == mv else 44)
            gk = ease_out((k - self.PAS_BARRE * i) / self.DUREE_BARRE) if k >= 0 else 0.0
            L = c["pct"] * K * gk
            d.rectangle((x0, by - 2, x0 + 3, by + bh + 2), fill=mix(BLANC, dim))
            col = ROUGE if i == mv else BLEU
            if L > 3: d.rounded_rectangle((x0, by, x0 + L, by + bh), 6, fill=mix(col, dim))
            if k >= 0 and gk > 0.02:                                     # le pourcentage monte avec la barre, jusqu'à la valeur publiée
                v = c["pct"] if gk >= 1.0 else round(c["pct"] * gk * 2) / 2
                pop = 1 + 0.15 * (1 - ease_out((k - self.PAS_BARRE * i - self.DUREE_BARRE) / 5)) if gk >= 1.0 else 1.0
                txt = pct_txt(v) if gk >= 1.0 else ("%.1f" % v).replace(".", ",") + " %"
                d.text((x0 + L + 16, by + bh // 2 + 2), txt, font=cond((78 if i == mv else 46) * pop), fill=mix(ROUGE if i == mv else BLANC, dim), anchor="lm")
            if i == mv and hl > 0.4 and s.get("variation"):
                v = s["variation"]; fv = cond(34); tw = fv.getlength(v); bx = x0 + serif(32).getlength(c["nom"]) + 14
                d.rounded_rectangle((bx, yr + 8, bx + tw + 36, yr + 56), 24, fill=ROUGE)
                d.text((bx + 18, yr + 33), v, font=fv, fill=BLANC, anchor="lm")
            if i == mv: glow = (yr, hr); self.boite_mv = (XL, yr, XR, yr + hr)
        out = np.asarray(img, np.float32)[..., ::-1] / 255
        if glow and hl > 0:                                               # halo rouge autour de la ligne mise en valeur
            m = np.zeros((H, W), np.float32); m[glow[0] + 4:glow[0] + glow[1] - 4, XL:XR] = 1
            out = out + gblur(m, 34)[..., None] * bgr(ROUGE) * 0.16 * hl
        return np.clip(out, 0, 1)

    # ----- plans -----
    def studio(self, pl):
        n, a = pl["n"], pl["a"]
        plateau = construire_plateau()
        raw, views = self.cadrer(pl, haut=0.2); blocs = self.blocs(pl)
        swap = n - fr(self.SWAP_S); chart0 = self.graphique(-1)
        glass = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :, None] * np.linspace(1.0, 0.0, H, dtype=np.float32)[:, None, None]
        frames = []
        zoom_total = float(W / (Q0[1, 0] - Q0[0, 0]))
        for i in range(n):
            u = i / n
            g = u ** 1.25; wq = (Q0[1, 0] - Q0[0, 0]) * zoom_total ** g
            e = min(1.0, max(0.0, (wq - (Q0[1, 0] - Q0[0, 0])) / (W - (Q0[1, 0] - Q0[0, 0]))))
            if i == n - 1: e = 1.0 - (1 - e) * 0.5
            Q = (Q0 + (PLEIN - Q0) * e).astype(np.float32)
            Q = Q + np.array([np.sin(i / 22.0) * 5, np.cos(i / 17.0) * 4], np.float32) * (1 - e)
            Hp = cv2.getPerspectiveTransform(Q0, Q) @ np.diag([0.5, 0.5, 1.0])
            bg = cv2.warpPerspective(plateau, Hp, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32) / 255
            if i < swap: content = couleur(crop_916(raw[i], *views[i]))
            else:
                content = chart0.copy()
                if i < swap + 4: content = rgb_split(slices(content, 6, 90), 10 - 2 * (i - swap))      # l'écran se rafraîchit
            content = content * (0.97 + 0.03 * glass) + 0.035 * glass
            Hc = cv2.getPerspectiveTransform(CANVAS, Q)
            cw = cv2.warpPerspective(content, Hc, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
            mk = cv2.warpPerspective(np.ones((H, W), np.float32), Hc, (W, H), flags=cv2.INTER_LINEAR)[..., None]
            out = bg * (1 - mk) + cw * mk
            out = out + gblur(cw * mk, 22) * 0.22 * (1 - e)
            amt = 0.04 * ease_in((i - 92) / 40) * (1 - ease_in((i - 134) / 15))       # flou de vitesse, net à l'atterrissage
            if amt > 0.006: out = zoom_blur(out, amt, 10)
            out = grain(np.clip(out, 0, 1), 0.008)
            out = self.sous_titres(out, (a + i) / FPS, blocs)
            frames.append(self.bandeau(out, a + i))
        return frames, f"studio zoom {zoom_total:.2f}x, swap image {swap}"

    def chart_plan(self, pl):
        """rafale : les barres montent une par une, une barre = un demi-temps, poussée sur chaque barre ; punch : poussée sur la ligne de la figure,
        les autres estompées, variation, flash."""
        n, a = pl["n"], pl["a"]; frames = []; mode = pl.get("mode", "rafale"); k0 = a - self.DROPF
        for i in range(n):
            k = k0 + i
            if mode == "rafale":
                img = self.graphique(k)
                j = min(max((k) // self.PAS_BARRE, 0), 6); age = k - j * self.PAS_BARRE
                z = 1 + 0.025 * (1 - ease_out(age / 6.0)) if k >= 0 else 1.0
                if i < 3:
                    M = np.float32([[1, 0, (-10, 7, -4)[i]], [0, 1, (8, -6, 3)[i]]]); img = cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REPLICATE)
                    img = rgb_split(img, (8, 4, 2)[i])
                elif z > 1.0005:
                    M = cv2.getRotationMatrix2D((W / 2, H * 0.40), 0, z); img = cv2.warpAffine(img, M, (W, H), borderMode=cv2.BORDER_REPLICATE)
                img = self.bandeau(grain(img, 0.006), a + i)
            else:
                u = i / max(n - 1, 1); h = ease_out(i / 8.0)
                img = self.graphique(k, hl=h); x0, y0, x1, y1 = self.boite_mv; cy = (y0 + y1) / 2
                zr = 1.0 + 0.0 * ease_out(i / 6.0)                                     # la ligne rouge grossit (reste dans la zone sûre)
                big = cv2.warpAffine(img, cv2.getRotationMatrix2D((W / 2, cy), 0, zr), (W, H), borderMode=cv2.BORDER_REPLICATE)
                m = np.zeros((H, W), np.float32); m[int(y0 - 8):int(y1 + 8)] = 1; m = cv2.GaussianBlur(m, (0, 0), 6)[..., None]
                img = img * (1 - m) + big * m
                zc = 1.0 + 0.025 * ease_out(i / 10.0)                                    # poussée de l'ensemble (texte dans la zone sûre)
                img = cv2.warpAffine(img, cv2.getRotationMatrix2D((W / 2, cy), 0, zc), (W, H), borderMode=cv2.BORDER_REPLICATE)
                fl = np.zeros((H, W), np.float32); fl[int(y0 - 4):int(y1 + 4)] = 1
                img = img + cv2.GaussianBlur(fl, (0, 0), 40)[..., None] * bgr(ROUGE) * 0.35 * max(0.0, 1 - i / 14.0)      # lueur rouge
                if i < 4: img = img * (1 - (0.55 * (1 - i / 4.0))) + (0.55 * (1 - i / 4.0))              # flash
                if i < 2: img = rgb_split(img, 8 - 4 * i)
                img = grain(np.clip(img, 0, 1), 0.006)
            frames.append(img)
        return frames, f"graphique {mode}"

    def plan_tir(self, pl):
        """Plan de rafale : image réelle en couleur, poussée rapide qui accélère, fouetté (flou de mouvement) sur les 2 premières images, flash."""
        n = pl["n"]; pl.setdefault("zoom", [1.0, 1.22]); pl.setdefault("pousse", "in")
        raw, views = self.cadrer(pl, haut=pl.get("haut", 0.2)); sens = pl.get("sens", 1); frames = []
        for i in range(n):
            img = couleur(crop_916(raw[i], *views[i]))
            img = np.clip((img - 0.5) * 1.12 + 0.5, 0, 1)
            if i < 2: img = rgb_split(motion_blur(img, sens * (160 if i == 0 else 70), 0), 6 if i == 0 else 3)
            if i < 3: img = np.clip(img + 0.42 * (1 - i / 3.0), 0, 1)
            frames.append(img)
        return socle.flouter_textes(frames, pl["id"]), f"vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f}"   # textes du décor (pupitres) floutés : chaque texte n'apparaît qu'une fois

    def plan_sombre(self, pl, extra):
        """Plan réel assombri (comme motseul.py) + `extra(img, i, n)` : mots géants ou carton."""
        n = pl["n"]; pl.setdefault("zoom", [1.0, 1.06]); raw, views = self.cadrer(pl, haut=pl.get("haut", 0.2))
        crops = [crop_916(raw[i], *views[i]) for i in range(n)]
        g = pl.get("gamma") or gamma_pour(crops[::max(1, n // 6)], pl.get("cible", 0.13)); rng = np.random.default_rng(socle.skey(pl["id"]))
        frames = []
        for i in range(n):
            img = sombre(crops[i], g, rng, spot=tuple(pl.get("projecteur", (0.5, 0.30, 0.55, 0.40, 0.22))), sat=pl.get("sat", 0.8))
            frames.append(extra(img, i, n))
        return frames, f"vue {views[0][0]:.0f},{views[0][1]:.0f} h{views[0][2]:.0f} gamma {g:.2f}"

    def plan_mot(self, pl):
        mots = [m.replace("'", "’") for m, _ in pl["mots"]]; cols = [ROUGE_MOT if c == "rouge" else BLANC for _, c in pl["mots"]]
        a = pl["a"]
        def extra(img, i, n):
            img = poser(img, mots, cols, pl.get("y", 0.60) * H, i, em_max=pl.get("em", 230), plein=bool(pl.get("plein")))
            if a < self.DROPF + FPS and i < 2: img = rgb_split(img, 6 if i == 0 else 3)
            return img
        return self.plan_sombre(pl, extra)

    def plan_fin(self, pl):
        nom, suite = pl["lignes"]
        def extra(img, i, n):
            e = ease_out((i - 3) / 10)
            if e > 0:
                mots = nom.replace("'", "’").split(" "); k = e
                top = poser(img.copy(), mots, [BLANC] * len(mots), 0.52 * H, 10, em_max=190)
                img = img * (1 - k) + top * k
                f = cond(330); lay = Image.new("L", (W, H), 0); d = ImageDraw.Draw(lay)
                d.text((W / 2, 0.665 * H), suite, font=f, fill=255, anchor="mm")
                a = np.asarray(lay, np.float32) / 255 * k
                sh = np.clip(cv2.GaussianBlur(a, (0, 0), 30) * 1.4, 0, 1)[..., None] * 0.7
                img = img * (1 - sh) * (1 - a[..., None]) + a[..., None] * bgr(ROUGE)
            nf = fr(0.4); kk = max(0.0, (i - (n - nf)) / nf)
            return img * (1 - kk)
        return self.plan_sombre(pl, extra)

    def rendre(self, pl):
        t = pl["type"]
        frames, info = (self.studio(pl) if t == "studio" else self.chart_plan(pl) if t == "graphique" else self.plan_tir(pl) if t == "tir"
                        else self.plan_mot(pl) if t == "mot" else self.plan_fin(pl))
        write_mov(frames, self.out / pl["clip"])
        print(f"  {pl['id']:5} {pl['n']:3} im  {info}")


if __name__ == "__main__":
    socle.lancer(FauxJT, sys.argv[1:], __doc__)
