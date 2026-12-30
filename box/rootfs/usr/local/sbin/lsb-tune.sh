#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — réglages système pour la lecture audio
# CPU : gouverneur « schedutil ». Comparé à « performance » le 2026-12-22 en
# 192 kHz / 24 bits (tampon de 20 ms, au repos et en charge) : aucune coupure
# avec l'un ou l'autre, et schedutil chauffe un peu moins.
GOV=schedutil
D=/sys/devices/system/cpu/cpufreq
# Le pilote de fréquence se charge après le début du démarrage : l'attendre.
i=0
while [ ! -e "$D/policy0/scaling_governor" ]; do
    i=$((i + 1))
    [ $i -gt 60 ] && { echo "pilote de fréquence absent, réglage non appliqué"; exit 1; }
    sleep 0.5
done
r=0
for p in "$D"/policy*; do
    echo "$GOV" > "$p/scaling_governor"
    g=$(cat "$p/scaling_governor")
    echo "$(basename "$p") : $g"
    [ "$g" = "$GOV" ] || r=1
done
exit $r
