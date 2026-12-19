#!/bin/bash
# Après le rendu Resolve d'une HD : son propre, contrôles, ménage, dépôt dans a-publier/a-programmer/ (programmation Studio).
# Usage : finir_hd.sh <id> <lot2|lot3…> <slug-figure> "<Légende>" "#tag1 #tag2 …"
# 1. attend hd/HD-<id>.mp4 stable ; 2. remet le mix WAV (AAC 320k, piège du son en cache Resolve) ;
# 3. affiche durée, LUFS / true peak, SSIM moyen contre l'aperçu, têtes coupées ;
# 4. supprime l'aperçu et les copies _30.mov ; 5. déplace la HD (une seule copie) dans a-publier/a-programmer/
#    (remplace la vidéo si elle y attend déjà : HD refaite) ; 6. note statut hd, fichier, légende dans _claude/etat.json.
set -euo pipefail
ID=$1; LOT=$2; SLUG=$3; LEGENDE=$4; TAGS=$5
R=~/Movies/highkey-gauchiste; G=$R/$LOT/_claude/gen/$ID; HD=$R/hd/HD-$ID.mp4; AP=$R/preview/apercu-$ID.mp4
PY=~/.claude/_desactive-2026-11-12/skills/resolve-studio-editor/.venv/bin/python
for _ in $(seq 1 120); do [ -f "$HD" ] && [ $(( $(date +%s) - $(stat -f %m "$HD") )) -gt 15 ] && break; sleep 5; done
ffmpeg -v error -y -i "$HD" -i "$G/out/$ID-mix.wav" -map 0:v -map 1:a -c:v copy -c:a aac_at -b:a 320k -shortest -movflags +faststart "$HD.tmp.mp4"
rm -f "$HD"; mv "$HD.tmp.mp4" "$HD"
echo "durée $(ffprobe -v error -show_entries format=duration -of csv=p=0 "$HD") s"
ffmpeg -nostats -i "$HD" -af ebur128=peak=true -f null - 2>&1 | grep -E "^\s+(I|Peak):" | tr -s ' '
if [ -f "$AP" ]; then
  ffmpeg -v info -i "$HD" -i "$AP" -lavfi "[0:v]scale=540:960,fps=10[a];[1:v]fps=10[b];[a][b]ssim" -f null - 2>&1 | grep -o "All:[0-9.]*" | tail -1 | sed 's/^/SSIM moyen vs aperçu /'
fi
$PY $R/_claude/outils/checkcut.py "$HD" 2>&1 | grep -E "têtes coupées|^[0-9.]+s" || true
rm -f "$AP" "$R/hd/HD-$ID 2.mp4"; find "$G" -name "*_30.mov" -delete
mkdir -p "$R/a-publier/a-programmer"
mv "$HD" "$R/a-publier/a-programmer/$SLUG-$ID.mp4"
rm -f "$R/_claude/cache/avant-accroche/$SLUG-$ID.mp4"   # HD neuve : accroche.py doit repartir d'elle, pas d'un ancien original
python3 $R/_claude/outils/etat.py maj "$ID" statut=hd lot="$LOT" slug="$SLUG" fichier="a-publier/a-programmer/$SLUG-$ID.mp4" \
  legende="$LEGENDE" hashtags="$TAGS"
