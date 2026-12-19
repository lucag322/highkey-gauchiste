#!/bin/bash
# Programmation du 31/10 à 13 h : supprime G6, puis K4 (03/11), le reste du 08/11, le 09/11 et le 10/11.
# Les consignes sont écrites au départ, pour prendre les HD refaites et le mémo à jour.
set -u
O=~/Movies/highkey-gauchiste/_claude/outils
C=~/Movies/highkey-gauchiste/_claude/studio/chaine
cible=$(date -j -f "%Y-%m-%d %H:%M" "2026-10-31 13:00" +%s)
while [ "$(date +%s)" -lt "$cible" ]; do sleep 60; done
{
  echo "autorise: Supprimer,Programmer"
  python3 $O/studio-tache.py 2026-11-03 2026-11-08 \
    | sed 's/Ne clique jamais Supprimer, Publier/Ne clique jamais Publier/; s/ni Leave\./ni Leave. Supprimer : uniquement pour la vidéo de l'"'"'étape 0./' \
    | awk -v f="$C/0-suppr-g6.txt" '/^Vidéo 1 :/{while((getline l < f)>0) print l} {print}'
} > $C/4-g6-k4-r21.txt
python3 $O/studio-tache.py 2026-11-09 > $C/5-1109.txt
python3 $O/studio-tache.py 2026-11-10 > $C/6-1110.txt
exec $O/programmer-chaine.sh 0 $C/4-g6-k4-r21.txt $C/5-1109.txt $C/6-1110.txt
