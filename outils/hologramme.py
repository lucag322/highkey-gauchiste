"""Inserts « hologramme » du style phonk infographie (réf @nvidia.rtx.2060) : objets filaires teal #3FD6D0 en 3D sur fond sombre,
chiffre rouge #E4002B, étiquettes de données, carton final. Repris de lot8 I2 (hudI2.py) et lot9 I3 (hudI3.py).

Tous les textes restent dans la zone sûre TikTok (x 0,17-0,83 ; y 0,12-0,75). Apparition par balayage, sortie sèche sur la coupe.
Une scène = une fonction (i, n, p) -> image BGR float : i image du plan, n images, p paramètres de la scène tirés de edit.json
(les clés « …_mot » y deviennent « …_f », image du plan où le mot est dit). Scènes : SCENES ci-dessous. Une idée qui ne rentre
dans aucune scène = une nouvelle fonction ici, sur le même modèle.
"""
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont
from fx import gblur, grain, ease_out, vignette

W, H = 1080, 1920
TEAL = np.array([208, 214, 63], np.float32) / 255       # BGR de #3FD6D0 (hologramme de la réf)
BG = np.array([28, 24, 14], np.float32) / 255           # #0E181C
RED = np.array([0x2B, 0x00, 0xE4], np.float32) / 255     # BGR de #E4002B
BLANC = np.array([0.98, 0.98, 0.98], np.float32)
FB = "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf"; FA = "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf"
X0, X1 = int(0.19 * W), int(0.81 * W)                    # bornes des textes (marge sur la zone sûre 0,17-0,83)
_fc = {}
def F(path, px):
    k = (path, int(px))
    if k not in _fc: _fc[k] = ImageFont.truetype(path, int(px))
    return _fc[k]


# ---------------- primitives ----------------
def proj(p, ang, tilt, cam=5.2, f=1250, cx=W / 2, cy=H * 0.40):
    x, y, z = p; ca, sa = np.cos(ang), np.sin(ang)
    x, z = x * ca + z * sa, -x * sa + z * ca
    t = np.radians(tilt); y, z = y * np.cos(t) - z * np.sin(t), y * np.sin(t) + z * np.cos(t)
    s = f / (cam + z); return (cx + x * s, cy - y * s)
def P(a): return tuple(int(round(v)) for v in a)

def frame_hud(lay_lines, hud_txt):
    """Fond sombre + couche de traits (0..1) en teal avec halo + couche texte PIL (L) en teal."""
    img = np.zeros((H, W, 3), np.float32) + BG
    glow = gblur(lay_lines, 12) * 1.5 + gblur(lay_lines, 4) * 0.7
    img = img + (lay_lines + glow)[..., None] * TEAL
    t = np.asarray(hud_txt).astype(np.float32) / 255
    return img + (t + gblur(t, 6))[..., None] * TEAL

def finir(img):
    """Lignes de balayage, vignette, grain : la touche commune à toutes les scènes."""
    img[::4] *= 0.88
    return grain(np.clip(vignette(img, 0.45), 0, 1), 0.015)

def corners(d, top=150, bot=H - 330, m=60, L=90):
    for (x, y, sx, sy) in ((m, top, 1, 1), (W - m, top, -1, 1), (m, bot, 1, -1), (W - m, bot, -1, -1)):
        d.line((x, y, x + sx * L, y), fill=200, width=4); d.line((x, y, x, y + sy * L), fill=200, width=4)
    for yy in range(top + 110, bot - 90, 40): d.line((m, yy, m + (22 if yy % 200 == 60 else 10), yy), fill=120, width=2)

def red_number(img, txt, y, px, k, sub=None):
    """Chiffre rouge révélé gauche -> droite en 5 images, contour sombre, halo rouge ; sous-ligne teal."""
    pil = Image.new("L", (W, H), 0); dd = ImageDraw.Draw(pil)
    dd.text((W / 2, y), txt, font=F(FB, px), fill=255, anchor="mm")
    mask = np.asarray(pil).astype(np.float32) / 255
    wx = int(W * (0.15 + 0.75 * ease_out((k + 1) / 5))); mask[:, wx:] = 0
    st = cv2.dilate(mask, np.ones((15, 15), np.uint8))
    img = img * (1 - st[..., None] * 0.85)
    img = img + gblur(mask, 22)[..., None] * RED * 1.1
    img = img * (1 - mask[..., None]) + mask[..., None] * RED
    yl = int(y + px * 0.47); w = int(330 * ease_out((k - 1) / 8))
    if w > 0: img[yl:yl + 5, W // 2 - w:W // 2 + w] = TEAL
    if sub and k >= 3:
        pil = Image.new("L", (W, H), 0); dd = ImageDraw.Draw(pil)
        dd.text((W / 2, yl + 34), sub, font=F(FA, 26), fill=int(230 * min(1, (k - 2) / 3)), anchor="mm")
        t = np.asarray(pil).astype(np.float32) / 255; img = img + (t + gblur(t, 4) * 0.6)[..., None] * TEAL
    return img

def big_text(img, txt, y, px, k, col=None):
    """Mot blanc (ou couleur) révélé gauche -> droite en 4 images, contour sombre, léger halo teal."""
    pil = Image.new("L", (W, H), 0); ImageDraw.Draw(pil).text((W / 2, y), txt, font=F(FB, px), fill=255, anchor="mm")
    m = np.asarray(pil).astype(np.float32) / 255
    wx = int(W * (0.15 + 0.75 * ease_out((k + 1) / 4))); m[:, wx:] = 0
    st = cv2.dilate(m, np.ones((11, 11), np.uint8)); img = img * (1 - st[..., None] * 0.8)
    c = BLANC if col is None else col
    return img * (1 - m[..., None]) + m[..., None] * c + gblur(m, 8)[..., None] * TEAL * 0.35

def label_box(d, txt, y, a, px=56):
    """Étiquette encadrée centrée (texte teal via couche L), a = opacité 0..1."""
    ft = F(FA, px); bw = int(min(ft.getlength(txt) + 56, X1 - X0)); bh = int(px * 1.6); bx = int(W / 2 - bw / 2)
    d.rectangle((bx, y, bx + bw, y + bh), outline=int(255 * a), width=4)
    d.text((W / 2, y + bh / 2 + 4), txt, font=ft, fill=int(255 * a), anchor="mm")
    return bx, y, bw, bh

def floor(lay, tilt, cy, y0=-1.5, cam=5.2, val=0.28):
    for k in range(-10, 11):
        cv2.line(lay, P(proj((k * 0.45, y0, -4.5), 0, tilt, cam=cam, cy=cy)), P(proj((k * 0.45, y0, 4.5), 0, tilt, cam=cam, cy=cy)), val, 1, cv2.LINE_AA)
        cv2.line(lay, P(proj((-4.5, y0, k * 0.45), 0, tilt, cam=cam, cy=cy)), P(proj((4.5, y0, k * 0.45), 0, tilt, cam=cam, cy=cy)), val, 1, cv2.LINE_AA)

def edges(lay, pts, E, ang, tilt, cy, val, width=3, dash=False, cam=5.2):
    for a, b in E:
        p0 = np.array(proj(pts[a], ang, tilt, cam=cam, cy=cy)); p1 = np.array(proj(pts[b], ang, tilt, cam=cam, cy=cy))
        if not dash: cv2.line(lay, P(p0), P(p1), val, width, cv2.LINE_AA); continue
        n = 9
        for j in range(n):
            if j % 2: continue
            cv2.line(lay, P(p0 + (p1 - p0) * j / n), P(p0 + (p1 - p0) * (j + 1) / n), val, width, cv2.LINE_AA)

BOX_E = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]
QUAD_E = [(0, 1), (2, 3), (0, 2), (1, 3)]
def box(x0, x1, y0, y1, z0, z1): return [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]

def balayage(*couches, trait=True):
    """Les objets apparaissent de haut en bas en 5 images (ligne lumineuse au front du balayage)."""
    def f(i):
        rev = ease_out((i + 1) / 5); cut = int(H * 0.75 * rev)
        for c in couches: c[cut:] = 0
        if trait and rev < 1: couches[0][max(cut - 4, 0):cut] = 1.0
    return f


# ---------------- scènes ----------------
def maison(i, n, p):
    """Maison filaire qui tourne, toit qui disparaît (pointillés rouges qui clignotent) quand « toit » est dit.
    p : titre, titre_f (étiquette du haut), toit, toit_f (2e étiquette, reliée au faîte), chiffre, legende."""
    CY, C = H * 0.335, 6.6
    lay = np.zeros((H, W), np.float32); red = np.zeros((H, W), np.float32)
    tilt = 13 + 8 * ease_out(i / max(n - 1, 1)); ang = -0.55 + i * 0.012; f_toit = p["toit_f"]
    floor(lay, tilt, CY, cam=C)
    edges(lay, box(-1.0, 1.0, -1.5, 0.1, -0.8, 0.8), BOX_E, ang, tilt, CY, 1.0, 3, cam=C)                                  # murs
    edges(lay, [(-0.25, -1.5, 0.81), (0.25, -1.5, 0.81), (-0.25, -0.75, 0.81), (0.25, -0.75, 0.81)], [(0, 2), (1, 3), (2, 3)], ang, tilt, CY, 0.8, 2, cam=C)   # porte
    for wx in (-0.65, 0.4):                                                                                               # fenêtres
        edges(lay, [(wx, -0.55, 0.81), (wx + 0.3, -0.55, 0.81), (wx, -0.2, 0.81), (wx + 0.3, -0.2, 0.81)], QUAD_E, ang, tilt, CY, 0.7, 2, cam=C)
    roof = [(-1.0, 0.1, -0.8), (1.0, 0.1, -0.8), (-1.0, 0.1, 0.8), (1.0, 0.1, 0.8), (0, 1.0, -0.8), (0, 1.0, 0.8)]
    RE = [(0, 4), (1, 4), (2, 5), (3, 5), (4, 5)]
    if i < f_toit: edges(lay, roof, RE, ang, tilt, CY, 0.9, 3, cam=C)
    elif (i - f_toit) % 6 < 4: edges(red, roof, RE, ang, tilt, CY, 1.0, 4, dash=True, cam=C)
    balayage(lay, red)(i)
    hud = Image.new("L", (W, H), 0); d = ImageDraw.Draw(hud); corners(d)
    if i >= p["titre_f"]:
        label_box(d, p["titre"], int(H * 0.13), min(1.0, (i - p["titre_f"] + 1) / 3))
    if i >= f_toit:
        a = min(1.0, (i - f_toit + 1) / 3); bx, by, bw, bh = label_box(d, p["toit"], int(H * 0.198), a, 50)
        top = proj((0, 1.0, 0.8), ang, tilt, cam=C, cy=CY); d.line((W / 2, by + bh, top[0], top[1] - 12), fill=int(220 * a), width=3)
    img = frame_hud(lay, hud)
    img = img + (red + gblur(red, 10) * 1.4)[..., None] * RED
    img = red_number(img, p["chiffre"], H * 0.615, 190, i)
    if i >= 2: img = big_text(img, p["legende"], H * 0.695, 96, i - 2)
    return finir(img)

def immeuble(i, n, p):
    """Immeuble filaire dont les fenêtres s'allument étage par étage, ligne de scan ; fenêtres rouges (vides) quand le chiffre tombe.
    p : titre, titre_f (étiquette du haut), surtitre (petit texte au-dessus du chiffre), chiffre, chiffre_f, legende, legende_f."""
    CY, C = H * 0.34, 6.4
    lay = np.zeros((H, W), np.float32); red = np.zeros((H, W), np.float32)
    tilt = 10 + 6 * ease_out(i / max(n - 1, 1)); ang = -0.62 + i * 0.008; f_num = p["chiffre_f"]
    floor(lay, tilt, CY, -1.6, cam=C)
    X0b, X1b, Y0b, Y1b, Z0b, Z1b = -0.75, 0.75, -1.6, 1.25, -0.55, 0.55
    edges(lay, box(X0b, X1b, Y0b, Y1b, Z0b, Z1b), BOX_E, ang, tilt, CY, 1.0, 3, cam=C)
    scan = Y0b + (Y1b - Y0b) * ((i * 0.035) % 1.0)
    edges(lay, [(X0b, scan, Z1b), (X1b, scan, Z1b), (X1b, scan, Z0b)], [(0, 1), (1, 2)], ang, tilt, CY, 0.9, 2, cam=C)
    for r in range(7):                                                      # fenêtres : face avant (x) et face de côté (z)
        y0 = Y0b + 0.22 + r * 0.39; y1 = y0 + 0.22
        for c in range(4):
            x0 = X0b + 0.12 + c * 0.35; q = [(x0, y0, Z1b), (x0 + 0.2, y0, Z1b), (x0, y1, Z1b), (x0 + 0.2, y1, Z1b)]
            if (r * 4 + c) * 0.9 < i * 2.2: edges(red if i >= f_num and (r + c) % 3 == 0 else lay, q, QUAD_E, ang, tilt, CY, 0.75, 2, cam=C)
        for c in range(3):
            z0 = Z0b + 0.1 + c * 0.32; q = [(X1b, y0, z0), (X1b, y0, z0 + 0.18), (X1b, y1, z0), (X1b, y1, z0 + 0.18)]
            if (r * 3 + c) * 0.9 < i * 2.2: edges(lay, q, QUAD_E, ang, tilt, CY, 0.6, 1, cam=C)
    balayage(lay, red)(i)
    hud = Image.new("L", (W, H), 0); d = ImageDraw.Draw(hud); corners(d)
    if i >= p["titre_f"]: label_box(d, p["titre"], int(H * 0.13), min(1.0, (i - p["titre_f"] + 1) / 3), 60)
    if p.get("surtitre"): d.text((W / 2, H * 0.565), p["surtitre"], font=F(FA, 54), fill=int(235 * min(1, (i + 1) / 3)), anchor="mm")
    img = frame_hud(lay, hud)
    img = img + (red + gblur(red, 8) * 1.2)[..., None] * RED * 0.8
    if i >= f_num: img = red_number(img, p["chiffre"], H * 0.625, 190, i - f_num)
    if i >= p["legende_f"]: img = big_text(img, p["legende"], H * 0.705, 100, i - p["legende_f"])
    return finir(img)

def egalite(i, n, p):
    """Deux colonnes égales qui montent, « = » rouge entre les sommets et un seul chiffre au-dessus.
    p : gauche [lignes], droite [lignes] (sous chaque colonne), chiffre, source (petite ligne du bas)."""
    lay = np.zeros((H, W), np.float32); cy = H * 0.47
    tilt = 12; ang = -0.30 + i * 0.012
    floor(lay, tilt, cy, -1.4)
    HM = 2.6; g1 = ease_out((i + 1) / 6); g2 = ease_out((i - 1) / 6)
    edges(lay, box(-1.25, -0.4, -1.4, -1.4 + HM * g1, -0.4, 0.4), BOX_E, ang, tilt, cy, 1.0, 3)
    if i >= 2: edges(lay, box(0.4, 1.25, -1.4, -1.4 + HM * g2, -0.4, 0.4), BOX_E, ang, tilt, cy, 1.0, 3)
    for k in range(1, 8):
        for (x0, x1, g) in ((-1.25, -0.4, g1), (0.4, 1.25, g2)):
            yy = -1.4 + HM * max(g, 0) * k / 8
            if g > 0: cv2.line(lay, P(proj((x0, yy, 0.4), ang, tilt, cy=cy)), P(proj((x1, yy, 0.4), ang, tilt, cy=cy)), 0.35, 1, cv2.LINE_AA)
    hud = Image.new("L", (W, H), 0); d = ImageDraw.Draw(hud); corners(d)
    b1 = proj((-0.82, -1.4, 0.4), ang, tilt, cy=cy); b2 = proj((0.82, -1.4, 0.4), ang, tilt, cy=cy)
    a1 = min(1, (i + 1) / 4); a2 = min(1, max(0, (i - 1) / 4))
    for (b, a, lignes) in ((b1, a1, p["gauche"]), (b2, a2, p["droite"])):
        for k, l in enumerate(lignes): d.text((b[0], b[1] + 46 + 50 * k), l, font=F(FA, 46), fill=int(235 * a), anchor="mm")
    d.text((W / 2, H * 0.715), p["source"], font=F(FA, 26), fill=int(170 * a1), anchor="mm")
    balayage(lay, trait=False)(i)
    img = frame_hud(lay, hud)
    if i >= 6:
        t1 = proj((0.0, -1.4 + HM, 0.4), ang, tilt, cy=cy)
        img = big_text(img, "=", t1[1] + 20, 120, i - 6, RED)
        img = red_number(img, p["chiffre"], t1[1] - 150, 150, i - 6)
    return finir(img)

def horloge(i, n, p):
    """Horloge filaire dont les aiguilles tournent puis s'arrêtent sur le mot ; étiquette reliée au cadran, mot blanc, chiffre rouge.
    p : titre (étiquette du haut), mot, mot_f (mot blanc, arrêt des aiguilles), chiffre, chiffre_f, source (sous le chiffre)."""
    CY = H * 0.37
    lay = np.zeros((H, W), np.float32)
    tilt = 14 + 10 * ease_out(i / max(n - 1, 1)); ang = -0.40 + i * 0.008
    pj = lambda q: P(proj(q, ang, tilt, cy=CY))
    floor(lay, tilt, CY)
    R = 1.15; th = np.linspace(0, 2 * np.pi, 96)
    for zz in (-0.14, 0.14):
        pts = np.array([pj((R * np.cos(t), R * np.sin(t), zz)) for t in th], np.int32); cv2.polylines(lay, [pts], True, 1.0, 3, cv2.LINE_AA)
    for t in th[::4]: cv2.line(lay, pj((R * np.cos(t), R * np.sin(t), -0.14)), pj((R * np.cos(t), R * np.sin(t), 0.14)), 0.6, 1, cv2.LINE_AA)
    for h in range(60):
        t = np.pi / 2 - h * np.pi / 30; r0 = R * (0.80 if h % 5 == 0 else 0.90)
        cv2.line(lay, pj((r0 * np.cos(t), r0 * np.sin(t), 0.15)), pj((R * 0.96 * np.cos(t), R * 0.96 * np.sin(t), 0.15)),
                 1.0 if h % 5 == 0 else 0.5, 3 if h % 5 == 0 else 1, cv2.LINE_AA)
    sp = ease_out(min(1, (i + 1) / max(p["mot_f"] + 4, 1)))
    am = np.pi / 2 - 2 * np.pi * 3 * sp; ah = np.pi / 2 - 2 * np.pi * 0.25 * sp
    cv2.line(lay, pj((0, 0, 0.16)), pj((0.86 * R * np.cos(am), 0.86 * R * np.sin(am), 0.16)), 1.0, 4, cv2.LINE_AA)
    cv2.line(lay, pj((0, 0, 0.16)), pj((0.55 * R * np.cos(ah), 0.55 * R * np.sin(ah), 0.16)), 1.0, 7, cv2.LINE_AA)
    cv2.circle(lay, pj((0, 0, 0.16)), 9, 1.0, 3, cv2.LINE_AA)
    balayage(lay)(i)
    hud = Image.new("L", (W, H), 0); d = ImageDraw.Draw(hud); corners(d)
    if i >= 3:
        a = min(1.0, (i - 2) / 3); bx, by, bw, bh = label_box(d, p["titre"], int(H * 0.135), a, 60)
        top = pj((0, R, 0.14)); d.line((W / 2, by + bh, top[0], top[1]), fill=int(220 * a), width=3)
        d.ellipse((top[0] - 9, top[1] - 9, top[0] + 9, top[1] + 9), outline=int(255 * a), width=3)
    if i >= p["mot_f"]: d.text((W / 2, H * 0.556), p["mot"], font=F(FB, 96), fill=int(255 * min(1.0, (i - p["mot_f"] + 1) / 3)), anchor="mm")
    img = frame_hud(lay, hud)
    if i >= p["chiffre_f"]: img = red_number(img, p["chiffre"], H * 0.645, 220, i - p["chiffre_f"], p.get("source"))
    return finir(img)

def comparaison(i, n, p):
    """Deux colonnes à l'échelle (axe depuis 0) : la gauche en teal, la droite en rouge avec son chiffre.
    p : gauche {valeur, lignes [2 lignes sous la colonne]}, droite {valeur, lignes}, source (petite ligne du bas)."""
    lay = np.zeros((H, W), np.float32); red = np.zeros((H, W), np.float32); cy = H * 0.47
    tilt = 12; ang = -0.32 + i * 0.012
    floor(lay, tilt, cy, -1.4, val=0.25)
    num = lambda s: float("".join(c for c in s if c.isdigit()))
    vg, vd = num(p["gauche"]["valeur"]), num(p["droite"]["valeur"]); HMAX = 3.1
    h1, h2 = HMAX * vg / max(vg, vd), HMAX * vd / max(vg, vd); g1 = ease_out((i + 1) / 7); g2 = ease_out((i - 2) / 7)
    def colonne(c, x0, x1, h):
        edges(c, box(x0, x1, -1.4, -1.4 + h, -0.4, 0.4), BOX_E, ang, tilt, cy, 1.0, 3)
        for k in range(1, 8):
            yy = -1.4 + h * k / 8
            cv2.line(c, P(proj((x0, yy, 0.4), ang, tilt, cy=cy)), P(proj((x1, yy, 0.4), ang, tilt, cy=cy)), 0.35, 1, cv2.LINE_AA)
    colonne(lay, -1.05, -0.25, h1 * g1)
    if i >= 3: colonne(red, 0.25, 1.05, h2 * g2)
    hud = Image.new("L", (W, H), 0); d = ImageDraw.Draw(hud); corners(d)
    top1 = proj((-0.65, -1.4 + h1 * g1, 0.4), ang, tilt, cy=cy); top2 = proj((0.65, -1.4 + h2 * max(g2, 0), 0.4), ang, tilt, cy=cy)
    base1 = proj((-0.65, -1.4, 0.4), ang, tilt, cy=cy); base2 = proj((0.65, -1.4, 0.4), ang, tilt, cy=cy)
    a1 = min(1, (i + 1) / 4)
    d.text((top1[0], top1[1] - 105), p["gauche"]["valeur"], font=F(FB, 84), fill=int(255 * a1), anchor="mm")
    for (b, a, lignes) in ((base1, a1, p["gauche"]["lignes"]), (base2, min(1, (i - 3) / 3) if i >= 4 else 0, p["droite"]["lignes"])):
        for k, l in enumerate(lignes[:2]): d.text((b[0], b[1] + 44 + 42 * k), l, font=F(FA, 38 if k == 0 else 30), fill=int((235 if k == 0 else 200) * a), anchor="mm")
    d.text((W / 2, H * 0.715), p["source"], font=F(FA, 26), fill=int(170 * a1), anchor="mm")
    balayage(lay, red, trait=False)(i)
    img = frame_hud(lay, hud)
    img = img + (red + gblur(red, 10) * 1.4)[..., None] * RED
    if i >= 4:
        pil = Image.new("L", (W, H), 0); ImageDraw.Draw(pil).text((top2[0], top2[1] - 110), p["droite"]["valeur"], font=F(FB, 104), fill=255, anchor="mm")
        m = np.asarray(pil).astype(np.float32) / 255
        wx = int(top2[0] - 200 + 400 * ease_out((i - 3) / 4)); m[:, wx:] = 0
        st = cv2.dilate(m, np.ones((11, 11), np.uint8)); img = img * (1 - st[..., None] * 0.85)
        img = img + gblur(m, 16)[..., None] * RED; img = img * (1 - m[..., None]) + m[..., None] * RED
    return finir(img)

SCENES = {"maison": maison, "immeuble": immeuble, "egalite": egalite, "horloge": horloge, "comparaison": comparaison}


# ---------------- sur le B-roll ----------------
def etiquette(img, k, titre, sous, box_y, point=None):
    """Cadre teal + titre + sous-titre, relié par un trait à un point de l'image (px sortie). Balayage 4 images."""
    a = ease_out((k + 1) / 4)
    lay = Image.new("L", (W, H), 0); d = ImageDraw.Draw(lay)
    ft = F(FB, 92); fs = F(FA, 28)
    bw = min(max(ft.getlength(titre), fs.getlength(sous)) + 60, X1 - X0); bx = W / 2 - bw / 2; bh = 150; by = box_y
    d.rectangle((bx, by, bx + bw * a, by + bh), outline=255, width=4)
    for (x, y, sx, sy) in ((bx - 10, by - 10, 1, 1), (bx + bw + 10, by - 10, -1, 1), (bx - 10, by + bh + 10, 1, -1), (bx + bw + 10, by + bh + 10, -1, -1)):
        if a > 0.5: d.line((x, y, x + sx * 30, y), fill=255, width=3); d.line((x, y, x, y + sy * 30), fill=255, width=3)
    if k >= 2 and point:
        px = bx + bw / 2; d.line((px, by + bh, px, by + bh + (point[1] - by - bh) * a), fill=220, width=3)
        d.line((px, point[1], point[0], point[1]), fill=220, width=3)
        d.ellipse((point[0] - 11, point[1] - 11, point[0] + 11, point[1] + 11), outline=255, width=4)
    txt = Image.new("L", (W, H), 0); dt = ImageDraw.Draw(txt)
    if k >= 1:
        dt.text((W / 2, by + 60), titre, font=ft, fill=255, anchor="mm")
        dt.text((W / 2, by + 122), sous, font=fs, fill=225, anchor="mm")
    L = np.asarray(lay).astype(np.float32) / 255; T = np.asarray(txt).astype(np.float32) / 255
    T[:, int(bx + (bw + 40) * a) + 1:] = 0
    sh = np.zeros((H, W), np.float32); sh[int(by):int(by + bh), int(bx):int(bx + bw * a)] = 0.62     # fond sombre derrière le cadre
    img = img * (1 - gblur(sh, 6)[..., None])
    img = img + (L + gblur(L, 5) * 1.2)[..., None] * TEAL
    img = img * (1 - T[..., None]) + T[..., None]
    return img + gblur(T, 8)[..., None] * TEAL * 0.35

def carton(img, k, lignes):
    """Carton final style hologramme sur le dernier plan. lignes [nom, suite] : le nom sur deux lignes en grand ; une suite en
    chiffres (« 2027 ») tombe en rouge sous le nom, image assombrie ; sinon (parti, ville) elle passe en petit sous le nom, bas
    de l'image assombri et visage laissé clair."""
    nom = lignes[0].split(" ", 1); suite = lignes[1] if len(lignes) > 1 else None; date = bool(suite) and suite.isdigit()
    if date:
        img = img * 0.42 + BG * 0.25; y1, y2, top, bot = 0.335, 0.425, 0.22, 0.70
    else:
        gy = np.clip((np.arange(H, dtype=np.float32) / H - 0.38) / 0.14, 0, 1)[:, None, None]
        img = img * (1 - 0.55 * gy) + BG * 0.25 * gy; y1, y2, top, bot = 0.565, 0.645, 0.50, 0.745
    lay = Image.new("L", (W, H), 0); d = ImageDraw.Draw(lay); corners(d, top=int(H * top), bot=int(H * bot))
    a = ease_out((k + 1) / 5)
    px = min([150] + [int(150 * (X1 - X0 + 120) / F(FB, 150).getlength(l)) for l in nom])
    txt = Image.new("L", (W, H), 0); dt = ImageDraw.Draw(txt)
    for l, y in zip(nom, (y1, y2)): dt.text((W / 2, H * y), l, font=F(FB, px), fill=255, anchor="mm")
    L = np.asarray(lay).astype(np.float32) / 255; T = np.asarray(txt).astype(np.float32) / 255
    T[:, int(W * (0.15 + 0.75 * a)):] = 0; L[int(H * top + H * (bot - top) * a):] = 0
    st = cv2.dilate(T, np.ones((13, 13), np.uint8)); img = img * (1 - st[..., None] * 0.8)
    img = img + (L + gblur(L, 5) * 1.2)[..., None] * TEAL
    img = img * (1 - T[..., None]) + T[..., None] * BLANC + gblur(T, 10)[..., None] * TEAL * 0.35
    if date and k >= 4: img = red_number(img, suite, H * 0.565, 250, k - 4)
    if suite and not date and k >= 3:
        ln = Image.new("L", (W, H), 0); ImageDraw.Draw(ln).text((W / 2, H * 0.72), suite, font=F(FA, 46), fill=int(240 * min(1, (k - 2) / 3)), anchor="mm")
        t2 = np.asarray(ln).astype(np.float32) / 255; img = img + (t2 + gblur(t2, 4) * 0.6)[..., None] * TEAL
        w = int(300 * ease_out((k - 3) / 6)); yl = int(H * 0.693)
        if w > 0: img[yl:yl + 5, W // 2 - w:W // 2 + w] = RED
    img[::4] *= 0.92
    return np.clip(img, 0, 1)
