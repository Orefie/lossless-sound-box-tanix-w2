#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# fabriquer.sh : télécharge les micrologiciels W1 d'origine (Amlogic), y applique nos modifications, contrôle le résultat.
# Les fichiers d'Amlogic ne sont pas dans ce dépôt. Versions fixées : noyau/w1.commit et ci-dessous, avec SOMMES.sha256
set -e; cd "$(dirname "$0")"
W1=https://raw.githubusercontent.com/Orefie/aml-w1-linux-6.x-mac80211/$(cat ../noyau/w1.commit)
KH=https://raw.githubusercontent.com/khadas/android_common_driver_modules_wifi_bt_bt_amlogic_sdio_driver_bt/a8ee9c62ae2c7092b8f1be54becef89178b8443f
# Réglages radio de la W1 (Amlogic), chez Ophub à une version fixée ; contrôlés par box/installeur/SOMMES.sha256
RF=https://raw.githubusercontent.com/ophub/firmware/4a8002f0cb1e7080093e5c04e0cd1eb82e13f05e/firmware/aml
(cd ../box/installeur; grep ' amlogic/' SOMMES.sha256 > /tmp/lsb-rf.$$; trap 'rm -f /tmp/lsb-rf.$$' EXIT
 sha256sum -c --status /tmp/lsb-rf.$$ 2>/dev/null && exit 0
 mkdir -p amlogic; while read -r _ f; do curl -sS -f -L -m 60 -o "$f" "$RF/${f#amlogic/}"; done < /tmp/lsb-rf.$$
 sha256sum -c --quiet /tmp/lsb-rf.$$; echo "réglages radio téléchargés et contrôlés")
sha256sum -c --status SOMMES.sha256 2>/dev/null && { echo "micrologiciels déjà en place"; exit 0; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
prendre() { curl -sS -f -L -m 60 -o "$T/$1" "$2"; echo "$3  $T/$1" | sha256sum -c --quiet; }
# Wi-Fi : réveil par paquet magique ; l'outil vérifie lui-même l'original et le résultat
prendre outil.py $W1/tools/w1_wowlan_fw.py 43903bddd332c23110442498c1b579ec70e0839f897d9bbf1eb8833e9a261c5b
prendre wifi.bin $W1/firmware/w1_wifi_fw.bin e4b91282a4a72b47ddd7daa1cea6051e7ba4144dc97b38f874ded421ac8b3b4d
python3 -I "$T/outil.py" "$T/wifi.bin" "$T/w1_wifi_fw.bin"
# Bluetooth 5a.30 : ne dort que pendant la veille de la box
prendre bt.bin $KH/w1_bt_fw_uart.bin 07e04ab55eeacf841d8f82feff88f10e0ad6fc8f4fe4dc7234e2358f2e11b08e
prendre outil-bt.py $W1/tools/w1_bt_fw.py 94b11f7f6553834b3c426d4318a7110d1a5636b6fe2dc9b613f5f25381b48ad2
python3 -I "$T/outil-bt.py" "$T/bt.bin" "$T/w1_bt_fw_uart.bin"
(cd "$T"; sha256sum -c --quiet "$OLDPWD/SOMMES.sha256")
cp "$T/w1_wifi_fw.bin" "$T/w1_bt_fw_uart.bin" .; echo "micrologiciels fabriqués et contrôlés"
