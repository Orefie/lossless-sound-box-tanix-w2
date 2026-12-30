#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# verifier-amont.sh : dit ce qui a changé dans les dépôts d'origine (ORIGINES.txt). Ne modifie rien.
# À lancer avant chaque image. Un changement se lit, s'essaie sur une box, puis se note dans ORIGINES.txt.
cd "$(dirname "$0")" || exit 1
voir() {
    t=$(mktemp)
    if ! curl -sS -f -m 40 -o "$t" "https://raw.githubusercontent.com/$1/$2/$3" 2> /dev/null; then echo "ILLISIBLE $1 $3"
    elif [ "$(git hash-object --no-filters "$t")" != "$4" ]; then echo "CHANGÉ    $1 $3 ($5 chez nous)"
    else echo "inchangé"; fi
    rm -f "$t"
}
export -f voir
echo "== Fichiers repris"
grep -v '^#' ORIGINES.txt | xargs -P8 -L1 bash -c 'voir "$@"' _ | sort | uniq -c
echo "== Dépôts entiers"
while read -r depot vu branche; do
    ici=$(git ls-remote "https://github.com/$depot" "${branche:-HEAD}" | cut -f1)
    if [ -z "$ici" ]; then echo "ILLISIBLE $depot"; elif [ "$ici" = "$vu" ]; then echo "inchangé  $depot"
    else echo "CHANGÉ    https://github.com/$depot/compare/${vu:0:12}...${ici:0:12}"; fi
done <<LISTE
sotux/aml_bt_modern 2213935557773630cc2bc3b8532b05fd0604445f
sotux/w1-aml 8079fa56a7786d0af3035505dd142e8c136ed2d7
7Ji/ampart 1539ff2f6fa73ef78dfde3ac585fb9c93244e85e
khadas/android_common_driver_modules_wifi_bt_wifi_amlogic_w1_wifi 0abe9152d34d262f9abc15b771dac8654e3ee8e0 refs/heads/khadas-vim-5-android-16
khadas/android_common_driver_modules_wifi_bt_bt_amlogic_sdio_driver_bt a8ee9c62ae2c7092b8f1be54becef89178b8443f refs/heads/khadas-vim-5-android-16
Orefie/aml-w1-linux-6.x-mac80211 $(cat noyau/w1.commit) refs/heads/linux-6.18
LISTE
echo "== Auteurs du support S905W2"
# Fichiers S4 : la copie de w2xg2022 est-elle différente de celle d'unifreq, suivie plus haut ?
grep '^unifreq/linux' ORIGINES.txt | awk '{print "w2xg2022/armbian-kernel", "main", $3, $4, $5}' | xargs -P8 -L1 bash -c 'voir "$@"' _ | sort | uniq -c
# devmfc : une nouvelle branche meson64-* veut dire un S4 porté sur un Linux plus récent
N=$(git ls-remote --heads https://github.com/devmfc/linux 'meson64-*' | sed 's#.*/##' | sort -V | tail -1)
if [ -z "$N" ]; then echo "ILLISIBLE devmfc/linux"; elif [ "$N" = meson64-6.14 ]; then echo "inchangé  devmfc/linux ($N)"; else echo "CHANGÉ    devmfc/linux : nouvelle branche $N"; fi
echo "== Linux"
V=$(sed -n 's/.* V=\([0-9.]*\);.*/\1/p' noyau/compiler.sh | head -1)
D=$(curl -sS -f -m 30 https://www.kernel.org/releases.json | grep -oE "\"version\": *\"${V%.*}\.[0-9]+\"" | grep -oE '[0-9.]+' | head -1)
if [ -z "$D" ]; then echo "ILLISIBLE kernel.org (ou série ${V%.*} terminée)"; elif [ "$D" = "$V" ]; then echo "inchangé  $V"; else echo "CHANGÉ    $V -> $D"; fi
