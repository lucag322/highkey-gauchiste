#!/bin/bash
# Programme dans TikTok Studio (studio.py, Playwright) chaque jour à chaque heure donnée, du premier au dernier jour inclus :
# toutes les vidéos en statut hd à 10 jours ou moins. Remplace programmer-chaine.sh (Codex) depuis le 30/10.
# toutes les vidéos en statut hd à 10 jours ou moins ; plusieurs heures = nouvel essai si la limite TikTok n'est pas encore levée
# (les vidéos déjà programmées sont sautées).
# Usage : programmer-studio.sh <AAAA-MM-JJ premier jour> <AAAA-MM-JJ dernier jour> <HH:MM[,HH:MM…]> [--sans-verif]
set -u
O=$(cd "$(dirname "$0")" && pwd); jour=$1; dernier=$2; heures=${3//,/ }
while [[ ! "$jour" > "$dernier" ]]; do
  for heure in $heures; do
    cible=$(date -j -f "%Y-%m-%d %H:%M" "$jour $heure" +%s)
    [ "$(date +%s)" -gt $((cible + 3600)) ] && continue          # heure déjà passée de plus d'une heure : on saute
    while [ "$(date +%s)" -lt "$cible" ]; do sleep 60; done
    echo "=== $(date '+%d/%m %H:%M') programmation"
    caffeinate -i uv run --no-project --with playwright==1.64.1 python "$O/studio.py" programmer tout "${@:4}"
    echo "=== code $?"
  done
  jour=$(date -j -v+1d -f "%Y-%m-%d" "$jour" +%Y-%m-%d)
done
