#!/bin/sh
# SPDX-License-Identifier: GPL-2.0
# LOSSLESS SOUND BOX — routage audio de la carte LSB (DTB meson-s4-s905w2-tanix_w2-lsb).
# D'après x98mini-audio.sh de w2xg2022 (dépôt d'Ophub, GPL-2.0).
# Modifications, dont la sortie S/PDIF optique : Copyright (C) 2026 Orefie
#
#   DEV=0   FRDDR_A -> TDMOUT_C   -> TOACODEC -> codec interne -> jack 3,5 mm
#   DEV=1   FRDDR_B -> TDMOUT_B   -> TOHDMITX -> HDMI
#   DEV=2   FRDDR_C -> SPDIFOUT_A -> broche GPIOH_4 -> optique
#
# Sur S4, le « SINK » qui transporte des échantillons propres dépend de la sortie
# (constaté par w2xg2022) : HDMI = SINK 1, jack = SINK 3, sinon souffle.
i=0
# Carte désignée par son nom : un DAC USB branché au démarrage peut prendre le n° 0
while [ ! -d /proc/asound/LSB ] && [ $i -lt 30 ]; do sleep 1; i=$((i+1)); done
C="amixer -c LSB -q sset"
for d in A B C; do
  for n in 1 2 3; do $C "FRDDR_$d SRC $n EN" off; done
done

# Jack 3,5 mm
$C 'FRDDR_A SINK 3 SEL' 'OUT 2'
$C 'FRDDR_A SRC 3 EN' on
$C 'TDMOUT_C SRC SEL' 'IN 0'
$C 'TOACODEC SRC' 'I2S C'
$C 'TOACODEC OUT EN' on
$C 'ACODEC' 100% on

# HDMI
$C 'FRDDR_B SINK 1 SEL' 'OUT 1'
$C 'FRDDR_B SRC 1 EN' on
$C 'TDMOUT_B SRC SEL' 'IN 1'
$C 'TOHDMITX I2S SRC' 'I2S B'
$C 'TOHDMITX' on

# S/PDIF optique (bit-perfect : gain désactivé, pas de mixage de canaux)
if amixer -c LSB sget 'SPDIFOUT_A SRC SEL' >/dev/null 2>&1; then
  $C 'FRDDR_C SINK 1 SEL' 'OUT 3'
  $C 'FRDDR_C SRC 1 EN' on
  $C 'SPDIFOUT_A SRC SEL' 'IN 2'
  $C 'SPDIFOUT_A Playback Gain Enable' off
  $C 'SPDIFOUT_A Playback Channels Mix' off
  amixer -c LSB -q cset name='SPDIFOUT_A Playback Switch' on,on
  amixer -c LSB -q cset name='SPDIFOUT_A Playback Volume' 255,255
fi

# Debian seul : rien de plus que le branchement
[ "${VOLUME_FACTICE:-1}" = 1 ] || exit 0

# Volume factice pour LSB HDMI (Squeezelite -V) : curseur LMS
# actif, flux bit-perfect ; lsb-cec reporte ce curseur sur le volume de l'ampli
python3 /usr/local/lib/lsb/lsb-dummy-volume.py LSB LSB_HDMI

# État HDMI de départ pour lsb-hdmi-hotplug.sh (ne relance Squeezelite que
# sur un vrai changement branché/débranché)
cat /sys/class/drm/card0-HDMI-A-1/status > /run/lsb-hdmi-hotplug.state 2>/dev/null
exit 0
