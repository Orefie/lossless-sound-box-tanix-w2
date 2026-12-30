#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — bouton caché dans la prise jack.

L'action part au relâchement ; l'afficheur montre laquelle pendant l'appui :
  - moins de 5 s : rien ;
  - 5 s, « -AP- » : ouvre le point d'accès LSB-Setup (lsb-netsetup) ;
  - 15 s, « PASS » clignote : remet le mot de passe de départ des Paramètres ;
  - plus de 30 s : bouton coincé, ou on a changé d'avis : rien.
Un bouton déjà appuyé au démarrage (flashage) est ignoré jusqu'au relâchement.

Entrée « bouton-jack » : adc-keys sur la voie 0 du convertisseur, voir le DTB.
"""
import json
import os
import select
import struct
import subprocess
import sys
import time

DEVICE = '/dev/input/by-path/platform-bouton-jack-event'
NET_FILE = '/run/lsb/net.json'              # lu par lsb-display
LIB = '/usr/local/lib/lsb/'
AP_SECS, PASS_SECS, STUCK_SECS = 5, 15, 30
EV_KEY, KEY_SETUP = 1, 141
EVENT = struct.Struct('llHHi')


def log(*a):
    print(*a, flush=True)


def display(text, blink=False, dur=STUCK_SECS):
    os.makedirs(os.path.dirname(NET_FILE), exist_ok=True)
    tmp = NET_FILE + '.bouton'
    with open(tmp, 'w') as f:
        json.dump({'text': text, 'blink': blink, 'until': time.time() + dur, 'always': True}, f)
    os.replace(tmp, NET_FILE)


def display_clear():
    # lsb-netsetup y remet le code si le point d'accès est ouvert
    try:
        os.remove(NET_FILE)
    except FileNotFoundError:
        pass


def run(script, option):
    r = subprocess.run([sys.executable, LIB + script, option], capture_output=True, text=True)
    log((r.stdout + r.stderr).strip())
    return r.returncode == 0


def open_ap():
    display_clear()
    if not run('lsb-netsetup.py', '--setup'):
        display('Err ', dur=5)


def reset_password():
    display('donE' if run('lsb_admin.py', '--reset') else 'Err ', dur=5)


class Button:
    """Durée d'appui -> étape affichée, puis action au relâchement."""

    def __init__(self):
        self.since = None                   # début de l'appui
        self.stage = 0                      # 0 rien, 1 point d'accès, 2 mot de passe

    def tick(self, now):
        if self.since is None:
            return
        held = now - self.since
        if held >= STUCK_SECS:
            log('Bouton appuyé plus de', STUCK_SECS, 's : ignoré')
            self.since, self.stage = None, 0
            display_clear()
        elif held >= PASS_SECS and self.stage < 2:
            self.stage = 2
            display('PASS', blink=True)
        elif held >= AP_SECS and self.stage < 1:
            self.stage = 1
            display('-AP-')

    def event(self, pressed, now):
        if pressed:
            self.since, self.stage = now, 0
            return
        self.tick(now)
        if self.since is None:              # appuyé avant le démarrage, ou coincé
            return
        log(f'Bouton relâché après {now - self.since:.1f} s')
        stage, self.since, self.stage = self.stage, None, 0
        if stage:
            (open_ap, reset_password)[stage - 1]()


def main():
    for _ in range(30):                     # module chargé un peu plus tard au démarrage
        if os.path.exists(DEVICE):
            break
        time.sleep(2)
    else:
        log('Pas de bouton dans ce DTB')
        return
    fd = os.open(DEVICE, os.O_RDONLY)
    button = Button()
    log('Bouton du jack prêt')
    while True:
        if select.select([fd], [], [], 0.2 if button.since is not None else None)[0]:
            for _, _, typ, code, value in EVENT.iter_unpack(os.read(fd, EVENT.size * 16)):
                if typ == EV_KEY and code == KEY_SETUP and value in (0, 1):
                    button.event(value == 1, time.monotonic())
        button.tick(time.monotonic())


if __name__ == '__main__':
    main()
