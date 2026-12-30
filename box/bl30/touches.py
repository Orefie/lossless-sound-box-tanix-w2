# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# Modification du BL30 en RAM, contre le flot « key code 524 » pendant la veille.
# Le BL30 règle l'horloge du convertisseur des touches à 1,2 MHz (24 MHz / 20). À cette vitesse, mesuré sous Linux
# sur cette box, une mesure ratée rend 2047 ou 2048, et 2048 est la valeur de la touche 524. 24 MHz / 256 = 94 kHz.
import struct
OFF=0xf6f81ff0
R=lambda f:f+OFF                      # adresse fichier -> RAM
a5=15
ori=lambda rd,rs,i:((i&0xfff)<<20)|(rs<<15)|(6<<12)|(rd<<7)|0x13
i4=lambda x:struct.pack('<I',x)
# (adresse, ancien, nouveau) ; exécuté seulement à l'entrée en veille
P=[(R(0x9841a),i4(ori(a5,a5,0x13)),i4(ori(a5,a5,0xff)))]
