# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# Deux modifications du BL30 en RAM, pour les touches pendant la veille.
# 1. Flot « key code 524 ».
# Le BL30 règle l'horloge du convertisseur des touches à 1,2 MHz (24 MHz / 20). À cette vitesse, mesuré sous Linux
# sur cette box, une mesure ratée rend 2047 ou 2048, et 2048 est la valeur de la touche 524. 24 MHz / 256 = 94 kHz.
import struct
OFF=0xf6f81ff0
R=lambda f:f+OFF                      # adresse fichier -> RAM
a5=15
ori=lambda rd,rs,i:((i&0xfff)<<20)|(rs<<15)|(6<<12)|(rd<<7)|0x13
i4=lambda x:struct.pack('<I',x)
# 2. Bouton du jack (touche 520) : appuyé, il donne presque 0 V, et le BL30 attend 90 (+ ou - 40). Nouvelle valeur : 30.
# (adresse, ancien, nouveau) ; lus seulement à l'entrée en veille
P=[(R(0x9841a),i4(ori(a5,a5,0x13)),i4(ori(a5,a5,0xff))),
   (R(0xa0ec8),i4(90),i4(30))]
