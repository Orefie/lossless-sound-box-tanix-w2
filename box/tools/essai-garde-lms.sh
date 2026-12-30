#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# Essai du plugin LSBGarde sur un LMS jetable, isolé du vrai (réseau, montages, base).
#   essai-garde-lms.sh avec|sans        (sur la box, en root ; dossier LSBGarde/ à côté)
# « sans » reproduit le bug d'origine. Rien n'est écrit hors de /srv/essai-lms-*.
#
# ATTENTION : server.prefs contient le chemin de la vraie base. Le 2026-12-23, une
# première version de cet essai l'a vidée. D'où les deux protections ci-dessous :
# tout le disque en lecture seule, et notre dossier à la place de celui de LMS.
set -u
X=${1:?avec ou sans}; ICI=$(cd "$(dirname "$0")" && pwd); D=/srv/essai-lms-$X
V=/var/lib/squeezeboxserver; N=/media/nas/musique
if [ -z "${DEDANS:-}" ]; then
    rm -rf "$D"; mkdir -p "$D"/{prefs,logs,cache,musique,vide,interdit,Plugins}
    find $N/ -mindepth 2 -maxdepth 2 -name '*.mp3' -size -6M | awk -F/ '{c[$5]++; if (c[$5]<=4 && NR<400) print}' | head -8 |
        while read -r f; do a="$D/musique/$(basename "$(dirname "$f")")"; mkdir -p "$a"; cp "$f" "$a/"; done
    [ "$X" = avec ] && cp -r "$ICI/LSBGarde" "$D/Plugins/"
    cp $V/prefs/server.prefs "$D/prefs/"
    touch "$D/ESSAI"; chown -R squeezeboxserver "$D"; chmod 000 "$D/interdit"
    DEDANS=1 exec unshare -n -m -p --fork --kill-child --mount-proc --propagation private nice -n 10 bash "$0" "$X"
fi
ip link set lo up
mount --bind "$D" $V && mount -t tmpfs tmpfs /tmp && mount -o remount,bind,ro / || exit 1
[ -f $V/ESSAI ] || { echo "dossier de LMS non remplacé, arrêt"; exit 1; }
touch /srv/ecriture 2>/dev/null && { echo "disque encore inscriptible, arrêt"; exit 1; }
D=$V; mount --bind "$D/musique" $N
runuser -u squeezeboxserver -- /usr/sbin/squeezeboxserver --prefsdir "$D/prefs" --logdir "$D/logs" --cachedir "$D/cache" --charset utf8 --quiet >"$D/sortie" 2>&1 &
rpc() { curl -s -m 20 -H 'Content-Type: application/json' -d "{\"id\":1,\"method\":\"slim.request\",\"params\":[\"$1\",[$2]]}" http://127.0.0.1:9000/jsonrpc.js; }
base() { python3 - "$D/cache/library.db" "$1" <<'P'
import sqlite3, sys
c = sqlite3.connect(f'file:{sys.argv[1]}?mode=ro', uri=True)
n, v = c.execute("select count(*), coalesce(sum(album is null or secs is null),0) from tracks where content_type != 'dir'").fetchone()
print(f'{sys.argv[2]:<52} fiches {n}, vides {v}', flush=True)
P
}
analyse() { rpc "" "$1" >/dev/null; sleep 2; for i in $(seq 1 60); do rpc "" '"rescan","?"' | grep -q '"_rescan":"\?0' && break; sleep 1; done; sleep 1; }
for i in $(seq 1 60); do rpc "" '"version","?"' | grep -q _version && break; sleep 1; done
M=02:00:00:00:00:99
analyse '"wipecache"'; base "départ, NAS présent"
squeezelite -n essai -o - -m $M -s 127.0.0.1 >/dev/null 2>&1 &
for i in $(seq 1 30); do rpc $M '"connected","?"' | grep -q '"_connected":"\?1' && break; sleep 1; done
etat() { echo "    lecteur : $(rpc $M '"playlist","tracks","?"' | grep -o '"_tracks":[^,}]*') $(rpc $M '"playlist","index","?"' | grep -o '"_index":[^,}]*') $(rpc $M '"mode","?"' | grep -o '"_mode":[^,}]*')"; }
garde() { grep -h "hors ligne" "$D/logs/scanner.log" | sed 's/^\[[^]]*\] [^ ]* ([0-9]*) /    analyse : /' | sort -u; }
joue() { rpc $M '"playlist","clear"' >/dev/null
         rpc $M "\"playlist\",\"play\",\"file://$N\"" >/dev/null; sleep 4; }
suivant() { for i in 1 2 3; do rpc $M '"playlist","index","+1"' >/dev/null; sleep 1.5; done; }
joue; etat
mount --bind "$D/vide" $N; suivant; base "lecture, partage démonté (dossier vide)"; umount $N; sleep 6
rpc $M '"playlist","index","2"' >/dev/null; sleep 2; base "  NAS revenu, lecture relancée"; etat
[ "$X" = sans ] && { analyse '"rescan"'; base "  + rescan : réparé ?"; analyse '"wipecache"'; joue; }
mount --bind "$D/interdit" $N; suivant; base "lecture, partage en erreur"; umount $N; sleep 6
[ "$X" = sans ] && analyse '"wipecache"'
mount --bind "$D/vide" $N; analyse '"rescan"'; base "analyse, NAS absent"; garde; umount $N
[ "$X" = sans ] && analyse '"wipecache"'
mount --bind "$D/vide" $N; analyse '"wipecache"'; base "analyse complète, NAS absent"; umount $N; sleep 1
[ "$X" = sans ] && analyse '"wipecache"'
f=$(find "$D/musique" -name '*.mp3' | sort | tail -1); rm "$f"; analyse '"rescan"'; base "NAS présent, 1 fichier vraiment supprimé + rescan"
joue; f=$(find "$D/musique" -name '*.mp3' | sort | tail -1); rm "$f"; rpc $M '"playlist","index","6"' >/dev/null; sleep 2
base "1 fichier supprimé, puis demandé en lecture"; analyse '"wipecache"'; base "analyse complète, NAS présent"
echo "--- journal"; grep -hE "hors ligne|File missing|Couldn.t (load|call)" "$D"/logs/server.log "$D/sortie" | sed 's/^\[[^]]*\] //' | cut -c1-150 | sort | uniq -c | sort -rn | head -8
