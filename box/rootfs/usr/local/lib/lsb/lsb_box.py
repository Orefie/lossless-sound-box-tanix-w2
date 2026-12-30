# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — qui est cette box, et quel LMS elle suit.

/etc/default/lsb-box, écrit par install.sh sur une box « lecteur seul » :
  LSB_NOM="LSB2"              début du nom de ses lecteurs (LSB2 HDMI...)
  LSB_MAC=02:4c:53:45:66      début de l'adresse de ses lecteurs, propre à chaque box
  LMS_HOST=192.168.1.20       LMS d'une autre LSB
Sans ce fichier : LSB complète, avec son propre LMS.
"""
import os
import re


def _lire(chemin):
    d = {'LSB_NOM': 'LSB', 'LSB_MAC': '02:4c:53:42:00', 'LMS_HOST': '127.0.0.1'}
    try:
        with open(chemin) as f:
            d.update(re.findall(r'^(\w+)="?([^"\n]*)"?$', f.read(), re.M))
    except OSError:
        pass
    return d


_BOX = _lire(os.environ.get('LSB_BOX', '/etc/default/lsb-box'))
NOM = _BOX['LSB_NOM']
PREFIX = _BOX['LSB_MAC'] + ':'          # 01 HDMI, 02 USB, 03 jack, 04 optique
HDMI = PREFIX + '01'
LMS_HOST = _BOX['LMS_HOST']
LECTEUR = LMS_HOST != '127.0.0.1'       # lecteur seul : LMS est sur une autre box
LMS_URL = f'http://{LMS_HOST}:9000'
LMS_RPC = os.environ.get('LMS_URL', LMS_URL + '/jsonrpc.js')
