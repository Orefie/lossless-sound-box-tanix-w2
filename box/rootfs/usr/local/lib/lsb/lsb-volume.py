#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — volume fixe à 100 % des sorties sans réglage (optique, jack).

Une seule fois, au premier démarrage : LMS doit d'abord connaître les lecteurs de la box.
"""
import glob
import re
import time

import lsb_output

FAIT = '/var/lib/lsb/volume-regle'


def fixes():
    """Lecteurs dont la fiche ne dit pas DVC=1 (volume réglable), hors USB."""
    for path in glob.glob('/etc/squeezelite/*.conf'):
        with open(path) as f:
            conf = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', f.read(), re.M))
        if conf.get('ENABLED', '1') == '1' and conf.get('DVC') != '1' and conf.get('HOTPLUG') != '1':
            yield conf['MAC']


def main():
    reste = set(fixes())
    while reste:
        try:
            for mac in reste & set(lsb_output.players()):
                lsb_output.lms(mac, 'playerpref', 'digitalVolumeControl', '0')
                if str(lsb_output.lms(mac, 'playerpref', 'digitalVolumeControl', '?').get('_p2')) == '0':
                    reste.discard(mac)
                    print('volume fixe :', mac, flush=True)
        except (OSError, ValueError):
            pass                            # LMS pas encore prêt
        time.sleep(3)
    with open(FAIT, 'w'):
        pass


if __name__ == '__main__':
    main()
