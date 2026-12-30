#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — appelé par udev (90-lsb-hdmi-hotplug.rules) à chaque
# événement HDMI. Si l'état branché/débranché a changé, redémarre
# squeezelite@hdmi : sinon il reste bloqué (fil de sortie en boucle) et LMS
# le perd jusqu'au prochain redémarrage.
CONN=/sys/class/drm/card0-HDMI-A-1/status
STATE=/run/lsb-hdmi-hotplug.state

sleep 1   # laisser le lien HDMI se stabiliser (rebonds du signal HPD)
NOW=$(cat "$CONN" 2>/dev/null) || exit 0
[ "$NOW" = "$(cat "$STATE" 2>/dev/null)" ] && exit 0
echo "$NOW" > "$STATE"

echo "HDMI : $NOW"
systemctl -q is-enabled squeezelite@hdmi.service 2>/dev/null || exit 0
# Linux voit le retour du câble avec plusieurs secondes de retard : la lecture a pu
# reprendre entre-temps. Si le son sort (le canal HDMI, FRDDR_B, avance), ne pas le couper.
irq() { awk '/fe330200\.audio-controller/ {print $2 + $3 + $4 + $5}' /proc/interrupts; }
if [ "$NOW" = connected ]; then
    A=$(irq); sleep 1; B=$(irq)
    if [ $(( ${B:-0} - ${A:-0} )) -ge 10 ]; then
        echo "Lecture déjà en cours, rien à relancer"
        exit 0
    fi
fi
echo "Redémarrage de squeezelite@hdmi"
systemctl restart squeezelite@hdmi.service
