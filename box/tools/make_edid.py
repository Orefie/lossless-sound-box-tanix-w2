#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""Génère un EDID (bloc de base + extension CEA-861) pour la box LOSSLESS SOUND BOX.

Pourquoi : sur S905W2 (Ophub, pilote meson-s4-dw-hdmi) le bus DDC ne répondait pas (jusqu'à notre noyau du 2026-12-23),
l'EDID lu fait 0 octet, le pilote traite l'écran comme DVI et coupe l'audio HDMI.
On fournit donc un EDID au noyau (drm.edid_firmware / debugfs edid_override).

Contenu : 1920x1080@60 (VIC 16) préféré, 1024x600@60 (petit écran 7"), HDMI VSDB (=> mode HDMI, audio actif),
LPCM 16/20/24 bits, 32 → 192 kHz, 2 ou 8 canaux.

--dvi : bloc de base seul (pas d'extension CEA ni de VSDB HDMI) => sortie en mode
        DVI, sans audio ni infoframes, pour les petits écrans qui restent noirs en
        HDMI (équivalent de hdmi_drive=1 sur Raspberry Pi).

usage : make_edid.py <sortie.bin> [--channels 2|8] [--dvi]
"""
import sys

def checksum(block):
    block[127] = (-sum(block[:127])) & 0xFF
    return block

def base_block(ext=1):
    b = bytearray(128)
    b[0:8] = bytes([0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00])
    # Fabricant "LSB" (3 lettres 5 bits), produit 0x0001, série 0
    m = (ord('L') - 64) << 10 | (ord('S') - 64) << 5 | (ord('B') - 64)
    b[8:10] = m.to_bytes(2, 'big')
    b[10:12] = (1).to_bytes(2, 'little')
    b[16], b[17] = 1, 2026 - 1990          # semaine, année
    b[18], b[19] = 1, 3                    # EDID 1.3
    b[20:25] = bytes([0x80, 80, 45, 0x78, 0x0A])  # numérique, 80x45 cm, gamma 2.2
    b[25:35] = bytes.fromhex('EE91A3544C99260F5054')  # chromaticité sRGB
    b[35:38] = bytes([0x21, 0x08, 0x00])   # timings établis
    b[38:54] = bytes([0xD1, 0xC0] + [0x01, 0x01] * 7)  # standard: 1920x1080@60
    # DTD 1 : 1920x1080@60, 148,5 MHz, 800x450 mm
    b[54:72] = bytes.fromhex('023A801871382D40582C450020C23100001E')
    # DTD 2 : nom de l'écran
    b[72:90] = bytes([0, 0, 0, 0xFC, 0]) + b'LOSSLESS-BOX\n'
    # DTD 3 : limites (56-75 Hz, 30-83 kHz, 170 MHz)
    b[90:108] = bytes.fromhex('000000FD00384B1E5311000A202020202020')
    # DTD 4 : 1024x600@60 CVT (petit écran 7", = hdmi_cvt 1024 600 60 du Raspberry Pi),
    # 49 MHz, 1024 1064 1168 1312 / 600 603 613 624, -hsync +vsync, 154x86 mm. Non préféré.
    b[108:126] = bytes.fromhex('241300204158182028683A009A560000001C')
    b[126] = ext                           # 1 extension (CEA), 0 en DVI
    return checksum(b)

def ecran7_block(khz, htot=1152, vtot=645):
    """EDID DVI du petit écran 7" (EDID réel lu sous Windows : fabricant ADA, 32 MHz,
    1024x600 à 43 Hz), avec son timing natif exact mais l'horloge donnée (kHz), car
    seule U-Boot règle l'horloge et ne connaît pas 32 MHz.
    H 1024 1064 1112 1152, V 600 613 616 645, -hsync -vsync.
    htot/vtot : totaux rallongés (porche arrière) pour retrouver 27,8 kHz / 43 Hz
    à une horloge plus haute (ex. 49 MHz -> htot 1767)."""
    b = bytearray(128)
    b[0:8] = bytes([0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x00])
    m = (ord('L') - 64) << 10 | (ord('S') - 64) << 5 | (ord('B') - 64)
    b[8:10] = m.to_bytes(2, 'big')
    b[10:12] = (7).to_bytes(2, 'little')
    b[16], b[17] = 1, 2026 - 1990
    b[18], b[19] = 1, 3
    b[20:25] = bytes([0x80, 15, 10, 0x78, 0x0A])
    b[25:35] = bytes.fromhex('EE91A3544C99260F5054')
    b[38:54] = bytes([0x01, 0x01] * 8)
    clk = khz // 10
    ha, hb, hfp, hsw = 1024, htot - 1024, 40, 48
    va, vb, vfp, vsw = 600, vtot - 600, 13, 3
    b[54:72] = bytes([clk & 0xFF, clk >> 8, ha & 0xFF, hb & 0xFF, (ha >> 8) << 4 | hb >> 8,
                      va & 0xFF, vb & 0xFF, (va >> 8) << 4 | vb >> 8,
                      hfp & 0xFF, hsw & 0xFF, (vfp & 0xF) << 4 | (vsw & 0xF),
                      (hfp >> 8) << 6 | (hsw >> 8) << 4 | (vfp >> 4) << 2 | (vsw >> 4),
                      154, 86, 0, 0, 0, 0x18])          # 0x18 : séparée, -h -v
    b[72:90] = bytes([0, 0, 0, 0xFC, 0]) + b'LSB-ECRAN7\n  '
    b[90:108] = bytes([0, 0, 0, 0x10, 0] + [0] * 13)
    b[108:126] = bytes([0, 0, 0, 0x10, 0] + [0] * 13)
    return checksum(b)

def cea_block(channels):
    video = bytes([0x90, 0x04, 0x1F, 0x03, 0x02, 0x01])   # VIC 16 natif, 4, 31, 3, 2, 1
    sad = bytes([(1 << 3) | (channels - 1), 0x7F, 0x07])   # LPCM, 32-192 kHz, 16/20/24 bits
    spk = bytes([0x01 if channels == 2 else 0x4F, 0, 0])   # FL/FR ou 7.1
    vsdb = bytes([0x03, 0x0C, 0x00, 0x10, 0x00])           # OUI HDMI, adresse 1.0.0.0
    blocks = (bytes([0x40 | len(video)]) + video +
              bytes([0x20 | len(sad)]) + sad +
              bytes([0x80 | len(spk)]) + spk +
              bytes([0x60 | len(vsdb)]) + vsdb)
    c = bytearray(128)
    c[0], c[1] = 0x02, 0x03
    c[2] = 4 + len(blocks)                 # offset des DTD (aucun ici)
    c[3] = 0x40                            # basic audio supporté
    c[4:4 + len(blocks)] = blocks
    return checksum(c)

def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    ch = 8 if '--channels' in sys.argv and sys.argv[sys.argv.index('--channels') + 1] == '8' else 2
    if '--ecran7' in sys.argv:
        khz = int(sys.argv[sys.argv.index('--ecran7') + 1])
        ht = int(sys.argv[sys.argv.index('--htotal') + 1]) if '--htotal' in sys.argv else 1152
        vt = int(sys.argv[sys.argv.index('--vtotal') + 1]) if '--vtotal' in sys.argv else 645
        open(sys.argv[1], 'wb').write(ecran7_block(khz, ht, vt))
        print(f"{sys.argv[1]} : 128 octets, DVI, écran 7\" à {khz} kHz, {ht}x{vt}")
        return
    if '--dvi' in sys.argv:
        data = base_block(ext=0)
        assert sum(data) % 256 == 0
        open(sys.argv[1], 'wb').write(data)
        print(f"{sys.argv[1]} : 128 octets, DVI (sans audio)")
        return
    data = base_block() + cea_block(ch)
    assert sum(data[:128]) % 256 == 0 and sum(data[128:]) % 256 == 0
    open(sys.argv[1], 'wb').write(data)
    print(f"{sys.argv[1]} : 256 octets, LPCM {ch} canaux, 32-192 kHz")

if __name__ == '__main__':
    main()
