#!/Users/luca.grousset/.claude/_desactive-2026-11-12/skills/resolve-studio-editor/.venv/bin/python
"""Accroche et boucle sur une HD déjà faite (règles rétention du 31/10, stats TikTok Studio :
2,5 à 9 % de vues complètes, décrochage avant le drop).

- coupe le noir du début (ancien écran « aura. ») : la vidéo s'ouvre sur une image ;
- pose l'accroche dès la première image, style texte TikTok (encadré blanc, texte noir), dans la zone
  sûre en haut, pendant DUREE secondes ;
- coupe le fondu au noir de la fin : la vidéo finit sur une image et repart en boucle.

Usage : accroche.py <id> "<accroche>" [--essai]
L'original est gardé dans _claude/cache/avant-accroche/ ; une seconde passe repart de cet original.
--essai écrit la vidéo dans _claude/cache/accroche-essai/ sans toucher à la HD ni à l'état.
"""
import json, re, shutil, subprocess, sys, tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

RACINE = Path.home() / "Movies/highkey-gauchiste"
OUTILS = RACINE / "_claude/outils"
W, H = 1080, 1920
DUREE = 2.5                      # accroche visible de 0 à DUREE s, fondu sur la dernière 0,3 s
HAUT = 0.14                      # haut de l'encadré (zone sûre : y ≥ 0,12)
LARGEUR_MAX = 0.66               # bloc centré ≤ 66 % de large (zones_tiktok.py)
POLICE = ("/System/Library/Fonts/Avenir Next.ttc", 2)   # Avenir Next Bold
NOIR = 22                        # luma moyenne sous NOIR = image noire
SOMBRE = 0.6                     # fin plus sombre que 60 % du plus clair des 2,5 dernières s = il y a un fondu
PAS_MAX = 0.25                   # un fondu baisse la luma image par image ; une coupe (carton sombre) saute d'un coup


def luma(video):
    """Luma moyenne (0-255) et temps de chaque image."""
    sortie = subprocess.run(["ffmpeg", "-nostdin", "-v", "info", "-i", str(video), "-vf",
                             "signalstats,metadata=print:key=lavfi.signalstats.YAVG", "-an", "-f", "null", "-"],
                            capture_output=True, text=True).stderr
    temps = [float(t) for t in re.findall(r"pts_time:([\d.]+)", sortie)]
    valeurs = [float(v) for v in re.findall(r"YAVG=([\d.]+)", sortie)]
    return list(zip(temps, valeurs))


def bornes(images, duree):
    """Début = première image non noire ; fin = première image du fondu au noir final.
    On remonte depuis la dernière image tant que la luma remonte doucement (fondu) ; un saut brusque
    (coupe vers un carton sombre) ou un palier arrête : le carton final est gardé."""
    debut = next((t for t, y in images if y > NOIR), 0.0)
    fin_imgs = [(t, y) for t, y in images if t >= duree - 2.5]
    ref = max((y for _, y in fin_imgs), default=0)
    if not fin_imgs or fin_imgs[-1][1] >= SOMBRE * ref:
        return debut, duree
    i = len(fin_imgs) - 1
    while i > 0 and 0.3 < fin_imgs[i - 1][1] - fin_imgs[i][1] < PAS_MAX * ref:
        i -= 1
    return debut, fin_imgs[i][0]


def image_accroche(texte, chemin):
    police = ImageFont.truetype(POLICE[0], 80, index=POLICE[1])
    # pas d'emoji (PIL ne les rend pas en couleur) ; « ? » et « ! » collés au mot (espace insécable)
    texte = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", texte).strip()
    texte = re.sub(r" ([?!:])", "\u00a0\\1", texte)
    d = ImageDraw.Draw(Image.new("RGBA", (W, H)))
    lignes, ligne = [], ""
    for mot in texte.split(" "):
        essai = f"{ligne} {mot}".strip()
        if d.textlength(essai, font=police) > W * LARGEUR_MAX - 60 and ligne:
            lignes.append(ligne)
            ligne = mot
        else:
            ligne = essai
    lignes.append(ligne)
    if len(lignes) > 2:
        raise SystemExit(f"accroche trop longue ({len(lignes)} lignes, 2 au plus) : {texte}")
    pas = 98
    larg = max(d.textlength(l, font=police) for l in lignes) + 60
    haut = pas * len(lignes) + 40
    x0, y0 = (W - larg) / 2, H * HAUT
    img = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0, y0, x0 + larg, y0 + haut], radius=26, fill=(255, 255, 255, 255))
    for i, l in enumerate(lignes):
        d.text((W / 2, y0 + 20 + pas * i + pas / 2), l, font=police, fill=(0, 0, 0, 255), anchor="mm")
    img.save(chemin)


def main(id, texte, essai=False):
    etat = json.loads((RACINE / "_claude/etat.json").read_text())
    hd = RACINE / etat[id]["fichier"]
    original = RACINE / "_claude/cache/avant-accroche" / hd.name
    if not original.exists():
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(hd, original)
    duree = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                           "-of", "csv=p=0", str(original)]))
    debut, fin = bornes(luma(original), duree)
    if fin - debut < 8:
        raise SystemExit(f"{id} : reste {fin - debut:.1f} s après coupe, vérifier la détection")
    sortie = RACINE / "_claude/cache/accroche-essai" / hd.name if essai else hd
    sortie.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / "accroche.png"
        image_accroche(texte, png)
        long = fin - debut
        filtre = (f"[1:v]format=rgba,fade=t=out:st={DUREE - 0.3}:d=0.3:alpha=1[a];"
                  f"[0:v][a]overlay=0:0:enable='lt(t,{DUREE})',format=yuv420p[v];"
                  f"[0:a]afade=t=in:d=0.03,afade=t=out:st={long - 0.06:.3f}:d=0.06[s]")
        tmp_sortie = Path(tmp) / hd.name
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{debut:.3f}", "-to", f"{fin:.3f}", "-i", str(original),
                        "-loop", "1", "-t", f"{long:.3f}", "-i", str(png), "-filter_complex", filtre,
                        "-map", "[v]", "-map", "[s]", "-c:v", "libx264", "-b:v", "20M", "-maxrate", "25M",
                        "-bufsize", "40M", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
                        "-color_trc", "bt709", "-c:a", "aac_at", "-b:a", "320k", "-movflags", "+faststart",
                        str(tmp_sortie)], check=True)
        shutil.move(tmp_sortie, sortie)
    print(f"{id} : {debut:.2f} → {fin:.2f} s ({long:.1f} s, avant {duree:.1f} s), accroche « {texte} » → {sortie}")
    if not essai:
        subprocess.run([sys.executable, str(OUTILS / "etat.py"), "maj", id, f"accroche={texte}"], check=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--essai"]
    if len(args) != 2:
        sys.exit(__doc__)
    main(*args, essai="--essai" in sys.argv)
