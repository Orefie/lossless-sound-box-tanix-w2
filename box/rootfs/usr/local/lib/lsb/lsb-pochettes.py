#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — pochettes d'avance.

LMS réduit une pochette à la première demande (0,1 à 0,5 s), puis la garde dans son
cache (10 ms). Après chaque analyse de la musique, ce script demande une fois chaque
pochette d'album aux tailles de l'écran et de la page web. Lancé toutes les 10 min par
lsb-pochettes.timer ; sans nouvelle analyse, il s'arrête aussitôt.

La préparation intégrée de LMS (customArtSpecs) ne convient pas : elle range l'image sans
« .jpg », et en PNG si l'original l'est, ce que l'écran ne sait pas lire.
"""
import http.client
import json
import os
import sys
import time

LMS = ('127.0.0.1', 9000)
SIZES = (640, 300, 200)     # lecture ; albums de la page web ; albums de l'écran
STATE = '/var/lib/lsb/pochettes.json'
SLOW = 0.03                 # plus court : déjà en cache
MAX_FAILS = 20              # de suite : NAS ou LMS absent, on réessaiera


def lms(*cmd):
    c = http.client.HTTPConnection(*LMS, timeout=30)
    try:
        c.request('POST', '/jsonrpc.js',
                  json.dumps({'id': 1, 'method': 'slim.request', 'params': ['', list(cmd)]}),
                  {'Content-Type': 'application/json'})
        return json.load(c.getresponse())['result']
    finally:
        c.close()


def fetch(cover, px):
    """Une pochette ; renvoie (JPEG reçu, durée)."""
    t = time.monotonic()
    c = http.client.HTTPConnection(*LMS, timeout=30)
    try:
        c.request('GET', f'/music/{cover}/cover_{px}x{px}_o.jpg')
        r = c.getresponse()
        r.read()
        ok = r.status == 200 and r.getheader('Content-Type') == 'image/jpeg'
    except (OSError, http.client.HTTPException):
        ok = False
    finally:
        c.close()
    return ok, time.monotonic() - t


def last_done():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def main():
    try:
        st = lms('serverstatus', 0, 0)
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return 0                    # LMS pas prêt : prochain passage
    todo = {'scan': str(st.get('lastscan', '')), 'sizes': list(SIZES)}
    if not todo['scan'] or str(st.get('rescan', '0')) not in ('0', '') or last_done() == todo:
        return 0
    albums = lms('albums', 0, 20000, 'tags:j').get('albums_loop', [])
    covers = list(dict.fromkeys(a['artwork_track_id'] for a in albums if a.get('artwork_track_id')))
    print(f'{len(covers)} pochettes, {len(SIZES)} tailles', flush=True)
    start, made, failed, row = time.monotonic(), 0, 0, 0
    for cover in covers:
        for px in SIZES:
            ok, took = fetch(cover, px)
            if ok:
                row = 0
            else:
                failed, row = failed + 1, row + 1
                if row >= MAX_FAILS:
                    print('NAS ou LMS absent : nouvel essai plus tard', flush=True)
                    return 0
            if took > SLOW:         # image fabriquée : laisser souffler la box
                made += 1
                time.sleep(took / 2)
    with open(STATE + '.tmp', 'w') as f:
        json.dump(todo, f)
    os.replace(STATE + '.tmp', STATE)
    print(f'{made} images préparées, {failed} illisibles, {time.monotonic() - start:.0f} s', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
