#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — une seule sortie à la fois (HDMI, optique, jack, USB).

Service : surveille les lecteurs LMS de la box. Une sortie se met à jouer (écran,
télécommande, application LMS...) : les autres s'arrêtent. Le dernier qui joue gagne.

Module (lsb-api, lsb-ir, lsb-bt) : move() fait passer la musique en cours sur une
autre sortie, au même endroit ; active() donne la sortie en service, current()
la même si elle est présente, sinon le HDMI. bluetooth() : sortie du son Bluetooth,
card() : sa carte son.
"""
import glob
import json
import os
import re
import time
import urllib.request

from lsb_box import HDMI, LMS_RPC as LMS, PREFIX   # lecteurs de cette box (/etc/squeezelite)

STATE = '/var/lib/lsb/output'         # MAC de la sortie en service
BT_FLAG = '/run/lsb-bt/playing'       # écrit par lsb-bt : sortie où joue le Bluetooth
BT_SOURCE = '/run/lsb-bt/source'      # présent : source Bluetooth choisie (écrit par lsb-bt)
BT_LAST = '/var/lib/lsb/bt-last'       # appareil Bluetooth choisi (adresse)
PERIOD = 1.0


def log(*a):
    print(*a, flush=True)


def lms(player, *params):
    body = json.dumps({'id': 1, 'method': 'slim.request',
                       'params': [player, list(params)]}).encode()
    req = urllib.request.Request(LMS, body, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.load(r).get('result', {})


def players():
    """Lecteurs de la box connectés à LMS : {MAC: en lecture}"""
    loop = lms('', 'players', '0', '20').get('players_loop', [])
    return {p['playerid']: bool(p.get('isplaying')) for p in loop
            if p['playerid'].startswith(PREFIX) and p.get('connected')}


def active():
    try:
        with open(STATE) as f:
            mac = f.read().strip()
    except OSError:
        mac = ''
    return mac if mac.startswith(PREFIX) else HDMI


def current():
    """Sortie en service, ou le HDMI si elle n'est plus là (DAC USB débranché) :
    LMS raccroche sans répondre quand on l'interroge sur un lecteur inconnu."""
    mac = active()
    return mac if mac in players() else HDMI


def card(mac):
    """(carte ALSA, volume réglé dans l'enceinte) d'une sortie, d'après sa fiche Squeezelite."""
    for path in glob.glob('/etc/squeezelite/*.conf'):
        with open(path) as f:
            conf = f.read()
        if f'MAC="{mac}"' in conf:
            dev = re.search(r'^DEVICE="hw:(.+)"', conf, re.M)
            if 'HOTPLUG=1' in conf:                # réglage propre à l'enceinte branchée
                try:
                    with open('/run/lsb-usb.conf') as f:
                        conf = f.read()
                except OSError:
                    pass
            return (dev.group(1) if dev else None,
                    bool(re.search(r'^EXTRA=.*-V PCM\b', conf, re.M)))
    return None, False


def plugged(mac):
    """Carte son présente ? (sans passer par LMS, qui peut être en train de démarrer)"""
    dev = card(mac)[0]
    name = re.search(r'CARD=(\w+)', dev or '')
    return bool(name) and os.path.exists(f'/proc/asound/{name.group(1)}')


def bluetooth():
    """Sortie du son Bluetooth : celle en service, le HDMI si elle est débranchée."""
    mac = active()
    return mac if mac == HDMI or plugged(mac) else HDMI


def set_active(mac):
    if mac == active() and os.path.exists(STATE):
        return
    tmp = f'{STATE}.{os.getpid()}'
    with open(tmp, 'w') as f:
        f.write(mac)
    os.replace(tmp, STATE)


def stop(mac):
    """Arrête une sortie sans toucher aux autres (d'abord hors du groupe)."""
    lms(mac, 'sync', '-')
    lms(mac, 'power', '0')


def position(st):
    return float(st.get('time') or 0)


def stop_others(keep, now):
    """Une seule sortie allumée : l'écran et la façade s'y fient en pause."""
    for mac in now:
        if mac != keep and lms(mac, 'power', '?').get('_power'):
            stop(mac)


def move(to):
    """Change de sortie. Pendant une lecture Bluetooth, le son Bluetooth suit
    (lsb-bt) : le lecteur LMS est éteint aussitôt, pour lui laisser la carte."""
    _move(to)
    if os.path.exists(BT_FLAG):
        lms(to, 'power', '0')


def _move(to):
    """Fait passer la liste de lecture sur la sortie « to », au même endroit. En
    lecture, la musique continue là-bas ; en pause ou arrêtée, elle attend."""
    now = players()
    if to not in now:
        raise ValueError('sortie absente')
    src = next((m for m, playing in now.items() if playing), active())
    if src == to or src not in now:
        set_active(to)
        stop_others(to, now)
        lms(to, 'power', '1', '1')
        return
    st = lms(src, 'status', '-', 1)
    if not st.get('playlist_tracks'):      # rien à transférer
        set_active(to)
        stop_others(to, now)
        lms(to, 'power', '1', '1')
        return
    playing, at = st.get('mode') == 'play', position(st)
    t0 = time.monotonic()
    lms(to, 'sync', '-')
    lms(to, 'power', '1', '1')             # 1 : sans relancer son ancienne liste
    lms(src, 'sync', to)                   # « to » prend la liste et la position de src
    set_active(to)
    stop(src)
    stop_others(to, now)
    lms(to, 'playlist', 'repeat', st.get('playlist repeat', 0))
    if playing:
        time.sleep(0.5)
        new = lms(to, 'status', '-', 1)
        if new.get('mode') != 'play' or (st.get('can_seek') and at > 5
                                         and position(new) < at - 5):
            opt = {'timeOffset': at} if st.get('can_seek') else {}
            lms(to, 'playlist', 'index', st['playlist_cur_index'], 0, 0, opt)
            log('transfert incomplet : lecture relancée')
    log(f'{src} -> {to} ({"lecture" if playing else st.get("mode")}, {at:.0f} s) '
        f'en {time.monotonic() - t0:.1f} s')


def choose(now, before, current):
    """Sortie à garder : celle qui vient de démarrer, sinon celle en service."""
    playing = [m for m, p in now.items() if p]
    pick = [m for m in playing if not before.get(m)] or playing
    return current if current in pick else pick[0] if pick else None


def main():
    before, down = {}, False
    log('Prêt, sortie en service :', active())
    while True:
        try:
            now = players()
            keep = choose(now, before, active())
            if keep:
                playing = [m for m, p in now.items() if p and m != keep]
                if playing or keep != active():
                    log(f'{keep} joue', f': arrêt de {", ".join(playing)}' if playing else '')
                    set_active(keep)
                    stop_others(keep, now)
                    now.update(dict.fromkeys(playing, False))
            before, down = now, False
        except (OSError, ValueError, KeyError) as e:
            if not down:
                log('LMS injoignable :', e)
            down = True
        time.sleep(PERIOD)


if __name__ == '__main__':
    main()
