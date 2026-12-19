# Refait chaque HD avec une légère variation (zoom 2 %, image un peu plus claire, son -0,1 dB,
# métadonnées retirées) : un fichier déjà envoyé à TikTok puis supprimé ressort en doublon (~0 vue).
# Usage : variantes.py <id>... ; écrit <nom>r.mp4 à côté et pointe l'état dessus.
import subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path.home() / "Movies/highkey-gauchiste/_claude/outils"))
import etat
RACINE = Path.home() / "Movies/highkey-gauchiste"
for id in sys.argv[1:]:
    e = etat.lire()[id]
    src = RACINE / e["fichier"]
    if src.stem.endswith("r"): print(f"{id} déjà refaite : {src.name}", flush=True); continue
    out = src.with_name(f"{src.stem}r.mp4")
    subprocess.run(["/opt/homebrew/bin/ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-map_metadata", "-1",
                    "-vf", "crop=iw*0.98:ih*0.98,scale=1080:1920:flags=lanczos,eq=brightness=0.012:saturation=1.04,setsar=1",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "15", "-pix_fmt", "yuv420p", "-r", "30",
                    "-c:a", "aac", "-b:a", "320k", "-af", "volume=0.985", "-movflags", "+faststart", str(out)], check=True)
    d = [float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)])) for f in (src, out)]
    if abs(d[0] - d[1]) > 0.1: sys.exit(f"{id} : durée {d[0]:.2f} → {d[1]:.2f}, état pas modifié")
    etat.maj(id, fichier=str(out.relative_to(RACINE)))
    print(f"{id} → {out.name} ({d[1]:.1f} s)", flush=True)
