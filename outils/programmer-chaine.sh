#!/bin/bash
# Enchaîne les appels Codex de programmation TikTok Studio sans intervention.
# Usage : programmer-chaine.sh "HHMM" lot1.txt [lot2.txt ...]
#   HHMM : heure de départ (attend jusque-là), "0" pour partir tout de suite.
#   Chaque lot est un fichier de consigne ; une ligne « autorise: X,Y » en tête fixe --autorise
#   (sinon « Programmer »), une ligne « apres: AAAA-MM-JJ HH:MM » attend cette date avant le lot.
# Si ChatGPT renvoie « usage limit », attend l'heure indiquée puis relance le même lot.
set -u
depart=$1; shift
attendre_jusqua() {  # $1 = date « AAAA-MM-JJ HH:MM »
  local cible; cible=$(date -j -f "%Y-%m-%d %H:%M" "$1" +%s) || return
  while [ "$(date +%s)" -lt "$cible" ]; do sleep 60; done
}
if [ "$depart" != "0" ]; then
  until [ "$(date +%H%M)" -ge "$depart" ] && [ "$(date +%H)" -lt 12 ]; do sleep 60; done
fi
for lot in "$@"; do
  autorise=$(sed -n 's/^autorise: //p' "$lot" | head -1); autorise=${autorise:-Programmer}
  apres=$(sed -n 's/^apres: //p' "$lot" | head -1)
  [ -n "$apres" ] && attendre_jusqua "$apres"
  consigne=$(grep -v '^autorise: \|^apres: ' "$lot")
  while :; do
    echo "=== $(date '+%H:%M') lot $(basename "$lot")"
    osascript -e 'tell application "Google Chrome" to activate'
    sortie=$(~/.local/bin/codex-gui --apps "Google Chrome,TextEdit" --autorise "$autorise" "$consigne" 2>&1)
    echo "$sortie" | tail -40
    if echo "$sortie" | grep -q "usage limit"; then
      quand=$(echo "$sortie" | grep -o 'try again at [^.]*' | head -1 | sed 's/try again at //; s/st,/,/; s/nd,/,/; s/rd,/,/; s/th,/,/')
      cible=$(date -j -f "%b %d, %Y %I:%M %p" "$quand" +%s 2>/dev/null \
        || date -j -f "%Y-%m-%d %I:%M %p" "$(date +%Y-%m-%d) $quand" +%s 2>/dev/null \
        || echo $(( $(date +%s) + 3600 )))
      [ "$cible" -lt "$(date +%s)" ] && cible=$((cible + 86400))  # heure seule déjà passée : demain
      echo "=== limite ChatGPT, reprise vers $(date -r "$cible" '+%H:%M')"
      while [ "$(date +%s)" -lt $((cible + 240)) ]; do sleep 60; done
      continue
    fi
    if echo "$sortie" | grep -qi "limite de vérifications"; then
      echo "=== limite TikTok du jour atteinte, chaîne arrêtée"; exit 0
    fi
    break
  done
done
echo "=== chaîne terminée $(date '+%H:%M')"
