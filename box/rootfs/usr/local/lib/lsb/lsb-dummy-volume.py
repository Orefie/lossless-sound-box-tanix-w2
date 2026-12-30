#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — réglages de volume ALSA factices (contrôles « utilisateur »).

Squeezelite lancé avec « -V LSB_HDMI » envoie le volume LMS à ce contrôle au
lieu de l'appliquer aux échantillons : le flux reste bit-perfect, et LMS peut
considérer le lecteur comme ayant un volume réglable (curseur actif dans
Material et les applis). Ces contrôles ne sont reliés à rien dans la carte
son ; lsb-cec lit le curseur LMS et pilote le volume de l'ampli par CEC.

Les contrôles utilisateur disparaissent avec la carte (au redémarrage) :
lsb-audio.sh les recrée à chaque boot, avant Squeezelite.

Usage : lsb-dummy-volume.py [CARTE] NOM [NOM...]   (ex. LSB LSB_HDMI)
"""
import ctypes
import ctypes.util
import errno
import sys

SND_CTL_ELEM_IFACE_MIXER = 2


def main():
    args = sys.argv[1:]
    card = args.pop(0) if len(args) > 1 else 'LSB'
    asound = ctypes.CDLL(ctypes.util.find_library('asound') or 'libasound.so.2')
    ctl = ctypes.c_void_p()
    if asound.snd_ctl_open(ctypes.byref(ctl), f'hw:CARD={card}'.encode(), 0) < 0:
        print(f'carte {card} introuvable', file=sys.stderr)
        return 1
    rc = 0
    for name in args:
        eid = ctypes.c_void_p()
        asound.snd_ctl_elem_id_malloc(ctypes.byref(eid))
        asound.snd_ctl_elem_id_set_interface(eid, SND_CTL_ELEM_IFACE_MIXER)
        asound.snd_ctl_elem_id_set_name(eid, f'{name} Playback Volume'.encode())
        # Demander d'abord : un ajout en double laisse une erreur dans dmesg
        info = ctypes.c_void_p()
        asound.snd_ctl_elem_info_malloc(ctypes.byref(info))
        asound.snd_ctl_elem_info_set_id(info, eid)
        present = asound.snd_ctl_elem_info(ctl, info) == 0
        asound.snd_ctl_elem_info_free(info)
        if present:
            print(f'contrôle « {name} » déjà présent')
            asound.snd_ctl_elem_id_free(eid)
            continue
        r = asound.snd_ctl_elem_add_integer(ctl, eid, ctypes.c_uint(1),
                                            ctypes.c_long(0), ctypes.c_long(100),
                                            ctypes.c_long(1))
        if r == 0:
            print(f'contrôle « {name} » créé')
        elif r == -errno.EBUSY:
            print(f'contrôle « {name} » déjà présent')
        else:
            print(f'contrôle « {name} » : erreur {r}', file=sys.stderr)
            rc = 1
        asound.snd_ctl_elem_id_free(eid)
    asound.snd_ctl_close(ctl)
    return rc


if __name__ == '__main__':
    sys.exit(main())
