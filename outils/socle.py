"""Socle commun des générateurs de style (ransom.py, aura.py…) : un edit = un fichier edit.json.

Le socle fait ce qui ne dépend pas du style : lire l'edit.json, caler le morceau pour que le kick du drop tombe
sur une image, caler chaque coupe sur la frappe réelle la plus proche, vérifier les règles communes, lire les
images d'une source (ralenti compris), mixer voix + musique à -14 LUFS, écrire plan-<id>.json (lu par hd.py)
et son.json, faire l'aperçu et mesurer l'écart coupes / frappes. Chaque style hérite de Edit et écrit
verifier_style() et rendre(plan).

edit.json, partie commune (temps « source » dans la vidéo source, temps « timeline » en secondes depuis le début) :
  id, lot, figure ; sources {CLE: {fichier (depuis la racine du projet), fps, url}} ;
  voix {src, in, out, a (timeline de in), gain_db (ou « auto » : voix 0,5 LU au-dessus du drop)} ;
  mots [[MOT, temps source], …] (toute la phrase, dans l'ordre) ;
  son {fichier, url, debut (temps du morceau à la timeline 0), drop (timeline visée du drop), bpm (tempo fixe : coupes sur
    la grille des temps partant du kick du drop ; sans bpm, sur les frappes détectées), frappes [timeline…] (frappes
    mesurées à la main, prioritaires : à donner quand une coupe doit tomber pile)} ;
  plans [ … ], chacun : id, type, fin (timeline visée, calée sur la frappe la plus proche ; « drop » pour le dernier
    plan avant le drop ; avec « libre »: true, pas calée : fin du dernier plan) ou fin_mot (indice du mot : la coupe tombe
    quand la figure le dit, sous la phrase), textes [{mots: [i0, i1], …}], pourquoi.
  textes [{mots: [i0, i1], …}] au niveau de l'edit (style qui fait passer un carton d'un plan à l'autre, ex. glow).
  Un plan avec "t": "synchro" montre la source au même moment que la voix.
  Mélenchon : dernier plan avec les lignes « JEAN-LUC MÉLENCHON » puis « 2027 » (carton, ou texte sur l'image selon le style).
"""
import sys
sys.dont_write_bytecode = True
import json, re, subprocess
from pathlib import Path
import numpy as np, cv2

OUTILS = Path(__file__).resolve().parent
sys.path.insert(0, str(OUTILS))
from hits import detect_hits
from fx import ease_out

HG = Path.home() / "Movies/highkey-gauchiste"
FF = "/opt/homebrew/bin/ffmpeg"; FPS = 30; W, H = 1080, 1920; SR = 48000
def fr(t): return int(round(t * FPS))
def hexc(h): h = h.lstrip("#"); return np.array([int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)], np.float32) / 255   # BGR
def rgb(h): h = h.lstrip("#"); return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
def skey(x): return sum((i + 1) * ord(c) for i, c in enumerate(str(x)))


class Erreur(Exception):
    """Règle de Luca ou de la mission non respectée : l'edit.json est à corriger."""


# ---------------- compositing ----------------
def paste(dst, rgba, cx, cy, scale=1.0, angle=0.0):
    h, w = rgba.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, scale); M[0, 2] += cx - w / 2; M[1, 2] += cy - h / 2
    c = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]], np.float32) @ M.T
    x0, y0 = max(0, int(c[:, 0].min()) - 1), max(0, int(c[:, 1].min()) - 1)
    x1, y1 = min(W, int(c[:, 0].max()) + 2), min(H, int(c[:, 1].max()) + 2)
    if x1 <= x0 or y1 <= y0: return
    M[0, 2] -= x0; M[1, 2] -= y0
    r = cv2.warpAffine(rgba, M, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    a = r[..., 3:4]; dst[y0:y1, x0:x1] = dst[y0:y1, x0:x1] * (1 - a) + r[..., :3] * a

def pop(f, f0, n=4, amp=0.12):
    if f < f0: return None
    u = min(1.0, (f - f0) / n); return 1 + amp * (1 - u) ** 2

def jit(key, k, amp=8.0, ang=1.5):
    r = np.random.default_rng(skey(key) * 1000 + k); return r.uniform(-amp, amp), r.uniform(-amp, amp), r.uniform(-ang, ang)

def write_mov(frames, path):
    p = subprocess.Popen([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-",
                          "-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le", "-vendor", "apl0", str(path)], stdin=subprocess.PIPE)
    for f in frames: p.stdin.write((np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8).tobytes())
    p.stdin.close(); p.wait()

def crop_916(img, cx, cy, vh):
    """Vue 9:16 de hauteur vh (px source) centrée (cx, cy), sortie 1080×1920."""
    s = W / (vh * 9 / 16)
    M = np.float32([[s, 0, W / 2 - cx * s], [0, s, H / 2 - cy * s]])
    return cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

def hauteurs_visage(chemin, s0, n, fps, sp, visage, zone):
    """Hauteur du visage suivi (px source) par image timeline, lissée (fenêtre 15) ; None sans visage."""
    import framing
    heads = framing.pick(framing.detect(chemin, s0, int(n * sp) + 2, fps), visage, zone)
    if not heads: return None
    hs = np.array([f[3] for f in heads], np.float32)
    k = 15; hs = np.convolve(np.pad(hs, (k // 2, k // 2), mode="edge"), np.ones(k) / k, "valid")
    return [float(hs[min(int(f * sp), len(hs) - 1)]) for f in range(n)]

def flouter_textes(frames, nom=""):
    """Textes du décor (numéros de sièges, affiches) lus par Apple Vision une image sur 4 et floutés sur tout le plan (masque
    adouci, marge 40 px) : sinon ils se lisent comme du texte sous l'interface TikTok. Décor seulement : à appeler avant nos textes."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        for i in range(0, len(frames), 4): cv2.imwrite("%s/%04d.jpg" % (d, i), (np.clip(frames[i], 0, 1) * 255 + 0.5).astype(np.uint8))
        subprocess.run([str(OUTILS / "texts"), d], check=True, capture_output=True)
        boites = [b for v in json.loads((Path(d) / "texts.json").read_text()).values() for b in v]
    if not boites: return frames
    m = np.zeros((H, W), np.float32)
    for x, y, w, h, _ in boites:
        m[max(0, int(y * H) - 40):int((y + h) * H) + 40, max(0, int(x * W) - 40):int((x + w) * W) + 40] = 1
    m = cv2.GaussianBlur(m, (0, 0), 12)[..., None]
    print(f"  {nom} : texte du décor flouté {sorted(set(t for *_, t in boites))}")
    return [g * (1 - m) + cv2.GaussianBlur(g, (0, 0), 14) * m for g in frames]

def lufs(path):
    r = subprocess.run([FF, "-hide_banner", "-i", str(path), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    return float(re.findall(r"I:\s+(-?[0-9.]+) LUFS", r)[-1])


# ---------------- l'edit ----------------
class Edit:
    STYLE = "?"          # nom du style dans plan-<id>.json
    MAX_S = 20.0         # durée max du style (mission)
    TEMPS_MIN = 1        # un plan dure au moins ce nombre de temps
    SOUS_VOIX_DB = -20   # musique sous la voix
    DEBUT_DB = -32       # musique à la timeline 0
    PASSE_BAS = True     # musique filtrée qui s'ouvre vers le drop
    PASSE_BAS_HZ = 380   # coupure du filtre
    FONDU_S = 0.30       # fondu de sortie de la musique
    VOIX_APRES_DROP = 0  # la phrase peut finir jusqu'à ce temps après le drop (s)

    def __init__(self, chemin):
        self.chemin = Path(chemin).resolve(); self.d = self.chemin.parent
        self.e = e = json.loads(self.chemin.read_text())
        self.id = e["id"]; self.out = self.d / "out"; self.cache = self.d / "cache"
        self.out.mkdir(exist_ok=True); self.cache.mkdir(exist_ok=True)
        self.caler_son()
        v = e["voix"]
        self.mots = [(m, v["a"] + t - v["in"]) for m, t in e["mots"]]
        self.decouper()
        self.verifier()

    def son_brut(self, t0, dur):
        import soundfile as sf
        info = sf.info(str(HG / self.e["son"]["fichier"]))
        x, _ = sf.read(str(HG / self.e["son"]["fichier"]), start=int(round(t0 * info.samplerate)), frames=int(round(dur * info.samplerate)),
                       dtype="float32", always_2d=True)
        if x.shape[1] == 1: x = np.repeat(x, 2, 1)
        if info.samplerate != SR:
            import scipy.signal as ss
            x = ss.resample_poly(x, SR, info.samplerate, axis=0).astype(np.float32)
        return x

    def caler_son(self):
        """Le kick du drop tombe pile sur une image : le morceau est décalé de moins d'1/2 image autour de « debut »."""
        s = self.e["son"]; debut, drop = s["debut"], s["drop"]
        cle = self.cache / f"frappes-{skey(json.dumps(s))}.json"
        if cle.exists(): h = json.loads(cle.read_text())
        else:
            h = [[t + debut - 0.5, b, f, l] for t, b, f, l in detect_hits(self.son_brut(debut - 0.5, self.MAX_S + 2))]
            cle.write_text(json.dumps(h))
        self.DROPF = fr(drop); self.DROP = self.DROPF / FPS
        if s.get("frappes"):                              # frappes mesurées : le morceau reste là où l'edit le pose (drop à moins d'1/2 image)
            self.debut = debut
        else:
            kicks = [x for x in h if x[1] == "kick"]
            k = min(kicks, key=lambda x: abs(x[0] - (debut + drop)))
            if abs(k[0] - (debut + drop)) > 0.15: raise Erreur(f"pas de kick à moins de 0,15 s du drop visé ({debut + drop:.2f} s du morceau)")
            self.debut = k[0] - self.DROP                 # temps du morceau à la timeline 0
        self.frappes = [(x[0] - self.debut, x[1], x[3]) for x in h if x[3] >= 0.04]

    def temps(self):
        """Instants où une coupe peut tomber : son.frappes (mesurées par l'agent) ; sinon, avec son.bpm (tempo fixe), la grille
        des temps partant du kick du drop ; sinon les frappes détectées (parfois une image trop tôt : une caisse faible gagne)."""
        s = self.e["son"]
        if s.get("frappes"): return [f + s["debut"] - self.debut for f in s["frappes"]]
        bpm = s.get("bpm")
        if not bpm: return [x[0] for x in self.frappes]
        T = 60 / bpm; return [self.DROP + k * T for k in range(-int(self.DROP / T), int((self.MAX_S - self.DROP) / T) + 2)]

    def caler(self, t):
        """Temps timeline visé -> temps réel le plus proche (moins de 0,12 s), puis l'image la plus proche."""
        if t == "drop": return self.DROPF
        f = min(self.temps(), key=lambda x: abs(x - t))
        if abs(f - t) > 0.12: raise Erreur(f"pas de frappe à moins de 0,12 s de {t:.2f} s : choisir une autre coupe")
        return fr(f)

    def decouper(self):
        a = 0
        for pl in self.e["plans"]:
            if "fin_mot" in pl: pl["bb"] = fr(self.mots[pl["fin_mot"]][1])          # coupe quand la figure dit ce mot
            else: pl["bb"] = fr(pl["fin"]) if pl.get("libre") else self.caler(pl["fin"])
            pl["a"] = a; pl["n"] = pl["bb"] - a; a = pl["bb"]
            pl["clip"] = f"{self.id}_{pl['id']}.mov"
            if pl.get("t") == "synchro":
                v = self.e["voix"]; pl["t"] = v["in"] + pl["a"] / FPS - v["a"]; pl["synchro"] = True
        self.FIN = a

    def pas(self):
        """Durée d'un temps : son.bpm, sinon écart médian entre kicks."""
        if self.e["son"].get("bpm"): return 60 / self.e["son"]["bpm"]
        k = [x[0] for x in self.frappes if x[1] == "kick"]
        return float(np.median(np.diff(k))) if len(k) > 1 else 60 / 130

    def verifier(self):
        """Règles communes à tous les styles, puis celles du style : toutes vérifiées avant de rendre une seule image."""
        e, plans = self.e, self.e["plans"]
        if self.FIN / FPS > self.MAX_S: raise Erreur(f"{self.FIN / FPS:.2f} s : {self.MAX_S:g} s max pour ce style")
        mini = int(min(self.pas(), 0.6) * self.TEMPS_MIN * FPS * 0.9)
        courts = [pl["id"] for pl in plans if pl["n"] < mini]
        if courts: raise Erreur(f"plan de moins de {self.TEMPS_MIN} temps : " + ", ".join(courts))
        v = e["voix"]
        if v["a"] + v["out"] - v["in"] > self.DROP + self.VOIX_APRES_DROP: raise Erreur("la phrase déborde sur le drop")
        if [pl["bb"] for pl in plans].count(self.DROPF) != 1: raise Erreur("un plan doit finir sur « drop »")
        if "mélenchon" in e["figure"].lower() and plans[-1].get("lignes") != ["JEAN-LUC MÉLENCHON", "2027"]:
            raise Erreur("Mélenchon : carton final « JEAN-LUC MÉLENCHON » puis « 2027 »")
        affiches = sorted(i for b in [b for pl in plans for b in pl.get("textes", [])] + e.get("textes", []) for i in range(*b["mots"]))
        if affiches != list(range(len(e["mots"]))):
            raise Erreur("chaque mot de la phrase s'affiche une fois, dans l'ordre (sous-titres) : vérifier les « mots » des textes")
        self.verifier_style()

    def verifier_style(self): pass

    def rendre(self, pl): raise NotImplementedError

    def sources(self, cle): return self.e["sources"][cle]

    def images(self, cle, t, n, vitesse=100):
        """n images timeline depuis le temps source t, en 1920×1080 (une source 4:3 ou verticale est bordée de noir, jamais étirée :
        ses coordonnées sont celles de l'image bordée) ; vitesse < 100 : ralenti interpolé (images inventées par flux optique
        ffmpeg, à la place de l'Optical Flow de Resolve)."""
        s = self.sources(cle)
        ech = "scale=1920:1080:flags=lanczos:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2"
        if vitesse < 100:
            vf = (f"{ech},setpts=PTS*{100 / vitesse:.4f},"
                  f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")
            p = subprocess.run([FF, "-v", "error", "-ss", "%.4f" % t, "-t", "%.3f" % (n * vitesse / 100 / FPS + 0.5), "-i", str(HG / s["fichier"]),
                                "-vf", vf, "-frames:v", str(n), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True)
            a = np.frombuffer(p.stdout, np.uint8).reshape(-1, 1080, 1920, 3)
            if not len(a): raise Erreur(f"source {cle} illisible à {t:.2f} s")
            return [a[min(i, len(a) - 1)].astype(np.float32) / 255 for i in range(n)]
        ts = [t + i / FPS for i in range(n)]; need = [int(round((x - t) * s["fps"])) for x in ts]
        p = subprocess.run([FF, "-v", "error", "-ss", "%.4f" % t, "-i", str(HG / s["fichier"]), "-frames:v", str(max(need) + 1),
                            "-vf", ech, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True)
        a = np.frombuffer(p.stdout, np.uint8).reshape(-1, 1080, 1920, 3)
        if not len(a): raise Erreur(f"source {cle} illisible à {t:.2f} s")
        return [a[min(i, len(a) - 1)].astype(np.float32) / 255 for i in need]

    def cadrer(self, pl, haut=0.17, suivi=False):
        """Images du plan (ralenti compris) et vue 9:16 (cx, cy, vh en px 1920×1080) par image, par framing.py : tête entière,
        logos hors zone, poussée avant seulement. Clés du plan : src, t, visage [x,y] ou fixe [x,y], vh, zoom [début, fin],
        dx (tête décalée vers le bord opposé au geste), haut (air au-dessus de la tête), ralenti, zone,
        punch [temps timeline…] (punch-in de +7 % en 4 images sur chaque temps fort, cumulés : jamais de dézoom),
        pousse (« in » : poussée qui accélère jusqu'à la coupe ; défaut régulière),
        auto (true, à la place de visage ou fixe : plan sans la figure qui parle, centre fixe choisi pour ne couper aucun visage).
        suivi : le cadre se resserre quand le visage rapetisse (caméra source qui recule)."""
        import framing
        s = self.sources(pl["src"]); chemin = str(HG / s["fichier"]); sfps = s["fps"]; n = pl["n"]
        framing.CACHE = str(self.cache / "visages")
        v = pl.get("ralenti", 100); sp = sfps / FPS * v / 100; s0 = int(round(pl["t"] * sfps))
        zone = pl.get("zone") or s.get("zone", [0, 0, 1920, 1080])
        vh = pl.get("vh") or min(zone[3] - zone[1], (zone[2] - zone[0]) * 16 / 9)   # défaut : toute la hauteur utile (le zoom part de là)
        raw = self.images(pl["src"], pl["t"], n, v)
        z0, z1 = pl.get("zoom", [1.0, 1.05]); punchs = [p * FPS - pl["a"] for p in pl.get("punch", [])]
        def pousse(f):
            u = f / max(n - 1, 1); z = z0 + (z1 - z0) * (u * u if pl.get("pousse") == "in" else u)
            for p in punchs:
                if f >= p - 1e-6: z *= 1 + 0.07 * ease_out((f - p) / 4)
            return z
        if pl.get("auto"): return raw, self.vue_auto(pl, chemin, s0, sfps, sp, zone, pousse)
        if not pl.get("visage"):
            return raw, framing.plan_views(chemin, s0, n, sfps, speed=sp, bounds=zone, vh=vh, zoom=pousse, fixed=pl["fixe"])[0]
        zoom = pousse
        hs = hauteurs_visage(chemin, s0, n, sfps, sp, pl["visage"], zone) if suivi else None
        if hs: zoom = lambda f: pousse(f) * max(1.0, hs[0] / hs[f])
        dx = pl.get("dx", 0)
        views, ok = framing.plan_views(chemin, s0, n, sfps, speed=sp, hint=pl["visage"], bounds=zone, vh=vh, zoom=zoom,
                                       top=pl.get("haut", haut), shake=(lambda f: (dx, 0)) if dx else None)
        if not ok: print(f"  ! {pl['id']} : pas de visage près de {pl['visage']} : cadre fixe sur ce point (vérifier la planche)")
        return raw, views

    def vue_auto(self, pl, chemin, s0, sfps, sp, zone, zoom):
        """Centre fixe qui ne coupe aucun visage de plus de 5 % de la vue (tête entière dedans ou dehors), le plus central et le plus
        large possible ; poussée lente comprise."""
        import framing
        n = pl["n"]; faces = framing.detect(chemin, s0, int(n * sp) + 2, sfps); faces = [faces[min(int(f * sp), len(faces) - 1)] for f in range(n)]
        x0b, y0b, x1b, y1b = zone; vmax = min(y1b - y0b, (x1b - x0b) * 16 / 9); best = None
        def coupes(views):
            k = 0
            for fl, (cx, cy, v) in zip(faces, views):
                vw = v * 9 / 16; a, b, c, d = cx - vw / 2, cy - v / 2, cx + vw / 2, cy + v / 2
                for f in fl:
                    if f[3] / v < 0.05: continue
                    hx0, hy0, hx1, hy1 = framing.head_box(f)
                    if not (hx0 >= a and hx1 <= c and hy0 >= b and hy1 <= d) and not (hx1 <= a or hx0 >= c or hy1 <= b or hy0 >= d): k += 1
            return k
        for vs in (1.0, 0.92, 0.85, 0.78, 0.7):
            v0 = vmax * vs; vw0 = v0 * 9 / 16
            for cy in sorted({y0b + v0 / 2, (y0b + y1b) / 2, y1b - v0 / 2}):
                for cx in np.arange(x0b + vw0 / 2, x1b - vw0 / 2 + 1, 12):
                    views = [(cx, cy, v0 / zoom(f)) for f in range(n)]
                    score = coupes(views) * 1000 + abs(cx - (x0b + x1b) / 2) / 400 + (1 - vs) * 3
                    if best is None or score < best[0]: best = (score, views)
        if best[0] >= 1000: print(f"  ! {pl['id']} : cadrage auto, des visages restent coupés")
        return best[1]

    def battements(self):
        return [fr(x[0]) for x in self.frappes if x[1] == "kick" and x[2] >= 0.12]

    def audio(self):
        import soundfile as sf, scipy.signal as ss
        v = self.e["voix"]; N = int(round(self.FIN / FPS * SR)); fin = self.FIN / FPS
        s = self.sources(v["src"])
        p = subprocess.run([FF, "-v", "error", "-ss", "%.3f" % v["in"], "-t", "%.3f" % (v["out"] - v["in"]), "-i", str(HG / s["fichier"]),
                            "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
        x = np.frombuffer(p.stdout, np.float32).reshape(-1, 2).copy(); env = np.ones(len(x), np.float32)
        k = int(0.03 * SR); env[:k] = np.linspace(0, 1, k); k = int(0.12 * SR); env[-k:] = np.linspace(1, 0, k)
        m = self.son_brut(self.debut, fin + 0.1)[:N]; t = np.arange(len(m)) / SR
        gain = v.get("gain_db", 0)
        if gain == "auto":                                          # voix 0,5 LU au-dessus des 4 s qui suivent le drop
            i0 = int(self.DROP * SR); tv, td = self.d / "tmp_v.wav", self.d / "tmp_d.wav"
            sf.write(tv, x, SR, subtype="FLOAT"); sf.write(td, m[i0:i0 + 4 * SR], SR, subtype="FLOAT")
            gain = lufs(td) + 0.5 - lufs(tv); tv.unlink(); td.unlink()
        voix = np.zeros((N, 2), np.float32); i0 = int(round(v["a"] * SR)); n = min(len(x), N - i0)
        voix[i0:i0 + n] = x[:n] * env[:n, None] * 10 ** (gain / 20)
        if self.PASSE_BAS:                                          # passe-bas qui s'ouvre : montée vers le drop
            lp = ss.sosfiltfilt(ss.butter(4, self.PASSE_BAS_HZ, "lp", fs=SR, output="sos"), m, axis=0).astype(np.float32)
            r = np.where(t < self.DROP, np.interp(t, [0, self.DROP - 1.5, self.DROP], [0.06, 0.22, 0.9]), 1.0).astype(np.float32)
            m = lp * (1 - r[:, None]) + m * r[:, None]
        vfin = v["a"] + v["out"] - v["in"]
        gdb = self.courbe_musique(t, vfin, fin)
        fo = np.ones(len(m), np.float32); k = int(self.FONDU_S * SR); fo[-k:] = np.linspace(1, 0, k)
        mus = np.zeros((N, 2), np.float32); mus[:len(m)] = m * (10 ** (gdb / 20) * fo)[:, None]
        sf.write(self.out / f"{self.id}-voix.wav", voix, SR, subtype="PCM_24"); sf.write(self.out / f"{self.id}-musique.wav", mus, SR, subtype="PCM_24")
        tmp = self.d / "tmp_mix.wav"; sf.write(tmp, voix + mus, SR, subtype="FLOAT")
        r = subprocess.run([FF, "-hide_banner", "-i", str(tmp), "-af", "loudnorm=I=-14:TP=-2.5:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True).stderr
        js = json.loads(r[r.rindex("{"):r.rindex("}") + 1])
        af = ("loudnorm=I=-14:TP=-2.5:LRA=11:measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true,aresample=48000"
              % (js["input_i"], js["input_tp"], js["input_lra"], js["input_thresh"], js["target_offset"]))
        subprocess.run([FF, "-v", "error", "-y", "-i", str(tmp), "-af", af, "-c:a", "pcm_s24le", str(self.out / f"{self.id}-mix.wav")], check=True)
        tmp.unlink(); print(f"audio : voix {gain:+.1f} dB, mix -14 LUFS (avant normalisation {js['input_i']} LUFS)")

    def courbe_musique(self, t, vfin, fin):
        """Gain de la musique (dB) à chaque instant : baissée sous la voix, remonte à la fin de la phrase, pleine au drop."""
        return np.interp(t, [0, 0.25, vfin - 0.4, self.DROP - 0.03, self.DROP, fin], [self.DEBUT_DB, self.SOUS_VOIX_DB, self.SOUS_VOIX_DB, -8, 0, 0])

    def plan(self):
        e = self.e; video = []
        for pl in e["plans"]:
            v = {"id": pl["id"], "clip": pl["clip"], "path": str(self.out / pl["clip"]), "s": 0, "e": pl["n"], "rec": pl["a"], "dur": pl["n"],
                 "clip_fps": FPS, "speed_pct": 100, "track": 1, "kind": pl["type"], "note": pl.get("pourquoi", "")}
            if pl.get("src"): v["source"] = {**self.sources(pl["src"]), "in_s": round(pl["t"], 3), "synchro": bool(pl.get("synchro"))}
            if pl.get("ralenti"): v["ralenti_pct"] = pl["ralenti"]
            if pl.get("photos"): v["photos"] = [{**self.sources(ph["src"]), "in_s": ph["t"], "cadre": ph["cadre"]} for ph in pl["photos"]]
            video.append(v)
        plan = {"name": f"{self.id} - {self.STYLE} - {e['figure']}", "fps": FPS, "w": W, "h": H, "duree_s": round(self.FIN / FPS, 3),
                "note": f"Plans ProRes 9:16 rendus par _claude/outils/{Path(sys.argv[0]).name} depuis {self.chemin.name}. "
                        "Ralentis déjà interpolés dans les plans : speed_pct 100 partout.",
                "phrase": " ".join(m for m, _ in e["mots"]), "video": video,
                "audio": [{"id": "mix", "clip": f"{self.id}-mix.wav", "path": str(self.out / f"{self.id}-mix.wav"), "rec": 0, "track": 1}]}
        (self.d / f"plan-{self.id}.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False))
        son = {"id": self.id, **e["son"], "debut_cale_s": round(self.debut, 4), "drop_timeline_s": round(self.DROP, 4),
               "coupes_timeline_s": [round(pl["bb"] / FPS, 4) for pl in e["plans"]],
               "frappes_timeline_s": [round(x[0], 4) for x in self.frappes if 0 <= x[0] <= self.FIN / FPS]}
        (self.d / "son.json").write_text(json.dumps(son, indent=1, ensure_ascii=False))

    def apercu(self):
        plan = json.loads((self.d / f"plan-{self.id}.json").read_text()); ins, fl = [], []
        for i, v in enumerate(plan["video"]):
            ins += ["-i", v["path"]]; fl.append(f"[{i}:v]trim=start_frame={v['s']}:end_frame={v['e']},setpts=PTS-STARTPTS,scale=540:960,setsar=1[v{i}]")
        k = len(plan["video"]); fl.append("".join(f"[v{i}]" for i in range(k)) + f"concat=n={k}:v=1:a=0[v]")
        sortie = HG / f"preview/apercu-{self.id}.mp4"
        subprocess.run([FF, "-v", "error", "-y", *ins, "-i", plan["audio"][0]["path"], "-filter_complex", ";".join(fl), "-map", "[v]", "-map", f"{k}:a",
                        "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "192k", "-shortest", str(sortie)], check=True)
        print("aperçu", sortie)
        subprocess.run(["bash", str(OUTILS / "verif_apercu.sh"), self.id, str(self.d / "planche.jpg")])

    def mesure(self):
        """Coupes détectées sur l'aperçu exporté contre les frappes réelles : < 20 ms attendu."""
        sortie = HG / f"preview/apercu-{self.id}.mp4"
        r = subprocess.run([FF, "-v", "info", "-i", str(sortie), "-vf", "scale=135:240,select='gt(scene,0.2)',showinfo", "-an", "-f", "null", "-"],
                           capture_output=True, text=True).stderr
        vues = [float(x) for x in re.findall(r"pts_time:([0-9.]+)", r)]
        pire = 0
        for pl in self.e["plans"][:-1]:
            if "fin_mot" in pl: continue                                 # coupe sur un mot, pas sur le son
            c = pl["bb"] / FPS; f = min(self.temps(), key=lambda x: abs(x - c))
            d = min(vues, key=lambda x: abs(x - c)) if vues else None
            e = ((d if d is not None and abs(d - c) < 0.1 else c) - f) * 1000; pire = max(pire, abs(e))
            print(f"  coupe {pl['id']:4} {c:6.3f} s (vue {d if d is None else round(d, 3)})  frappe {f:.4f}  écart {e:+.1f} ms")
        print(f"écart max coupes / frappes : {pire:.1f} ms" + ("" if pire < 20 else "  ← trop grand"))


def lancer(classe, args, doc):
    """Ligne de commande commune : <edit.json> [plans] [audio] [plan] [apercu] [mesure] [only=A1,C2]."""
    if not args or not args[0].endswith(".json"): sys.exit(doc)
    try:
        ed = classe(args[0])
    except Erreur as e:
        sys.exit(f"edit.json à corriger : {e}")
    only = [x for a in args[1:] if a.startswith("only=") for x in a.split("=", 1)[1].split(",")]
    etapes = {a for a in args[1:] if not a.startswith("only=")} or ({"plans"} if only else {"plans", "audio", "plan", "apercu"})
    print(f"{ed.id} : drop {ed.DROP:.3f} s, fin {ed.FIN / FPS:.2f} s, coupes {[pl['bb'] for pl in ed.e['plans']]}")
    try:
        if "plans" in etapes or only:
            for pl in ed.e["plans"]:
                if not only or pl["id"] in only: ed.rendre(pl)
    except Erreur as e:
        sys.exit(f"edit.json à corriger : {e}")
    if "audio" in etapes: ed.audio()
    if "plan" in etapes: ed.plan()
    if "apercu" in etapes: ed.apercu()
    if "mesure" in etapes: ed.mesure()
