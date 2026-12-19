#!/usr/bin/env python3
"""HD d'un edit sans Resolve : les générateurs rendent déjà chaque plan en ProRes 1080×1920, la HD n'est
que leur montage bout à bout + le mix. Sortie : hd/HD-<id>.mp4 (H.264 ~20 Mb/s, comme le rendu Resolve),
puis lancer finir_hd.sh comme avant.

Usage : hd.py <id> <lotN>
Refuse un plan avec ralenti (speed_pct ≠ 100) ou composite : ceux-là restent dans Resolve (Optical Flow,
prep_hd.py + hd_lot2.py).
"""
import json, subprocess, sys
from pathlib import Path

RACINE = Path.home() / "Movies/highkey-gauchiste"


def main(id, lot):
    g = RACINE / lot / "_claude/gen" / id
    plan = json.loads((g / f"plan-{id}.json").read_text())
    video = sorted(plan["video"], key=lambda v: v["rec"])
    resolve = [v["id"] for v in video if v.get("speed_pct", 100) != 100 or v.get("composite")]
    if resolve:
        sys.exit(f"ralenti ou composite sur {', '.join(resolve)} : HD dans Resolve (prep_hd.py + hd_lot2.py)")
    for a, b in zip(video, video[1:]):
        assert a["rec"] + (a["e"] - a["s"]) == b["rec"], f"trou ou chevauchement entre {a['id']} et {b['id']}"
    entrees, filtres = [], []
    for i, v in enumerate(video):
        entrees += ["-i", v.get("path") or str(g / "out" / v["clip"])]
        fps = v.get("clip_fps", 30)
        # Plan à une autre cadence : image la plus proche à 30 i/s, comme prep_hd.py.
        filtres.append(f"[{i}:v]trim=start_frame={v['s']}:end_frame={v['e']},setpts=PTS-STARTPTS"
                       f"{'' if fps == 30 else f',setpts=N/{fps}/TB,fps=30'},scale=1080:1920,setsar=1[v{i}]")
    n = len(video)
    filtres.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]")
    mix = plan["audio"][0].get("path") or str(g / "out" / plan["audio"][0]["clip"])
    sortie = RACINE / "hd" / f"HD-{id}.mp4"
    tmp = sortie.with_suffix(".tmp.mp4")  # finir_hd.sh attend HD-<id>.mp4 stable : il n'apparaît qu'une fois fini
    subprocess.run(["ffmpeg", "-v", "error", "-y", *entrees, "-i", mix, "-filter_complex", ";".join(filtres),
                    "-map", "[v]", "-map", f"{n}:a", "-c:v", "libx264", "-preset", "slow", "-b:v", "20M", "-maxrate", "25M",
                    "-bufsize", "40M", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
                    "-color_trc", "bt709", "-color_range", "tv", "-r", "30", "-c:a", "aac", "-b:a", "320k", "-shortest",
                    "-movflags", "+faststart", str(tmp)], check=True)
    tmp.replace(sortie)
    print(f"{sortie.relative_to(RACINE)} : {n} plans, {sum(v['e'] - v['s'] for v in video) / 30:.2f} s")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
