#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — télécommande infrarouge de la box (Tanix, NEC 0x4040).

Le récepteur meson-ir (DTB ir@84040) décode le NEC en matériel, mais le
protocole n'est pas activé au démarrage : on écrit « nec » dans
/sys/class/rc/rcN/protocols, puis on lit les codes (MSC_SCAN) sur son
périphérique d'entrée et on pilote LMS (JSON-RPC).

Touches (codes du keymap noyau rc-tanix-tx5max) :
  OK            lecture / pause          Droite/Gauche  morceau suivant/précédent
  Haut/Bas      favori suivant/précédent 1-9            favori n° 1 à 9
  0             lecture aléatoire        Vol+/Vol-      volume (LSB HDMI : ampli par CEC)
  Muet          sourdine de l'ampli (CEC)
  Marche/arrêt  coupe la musique et endort la box (lsb-veille) ; la même touche
                la réveille (écoutée par le BL30 pendant la veille)
  Accueil       sortie suivante : HDMI -> Optique -> Jack -> USB (affichée en
                façade) ; la musique suit
La télécommande pilote la sortie en service (lsb_output), même choisie ailleurs.
Favoris = liste « Favoris » de LMS : d'abord le dossier « Radios » (page Radios
de l'écran, lsb-api), puis les éléments jouables du premier niveau.
Messages en façade : /run/lsb/msg.json (lu par lsb-display).

Réglages : /etc/default/lsb-ir ; la page Paramètres (lsb_settings.py) peut changer la
fonction de chaque touche, sauf Marche/Arrêt, et le pas du volume.
"""
import glob
import json
import os
import select
import struct
import subprocess
import sys
import threading
import time
import urllib.request

import lsb_box
import lsb_cec
import lsb_output
import lsb_settings

LMS = lsb_box.LMS_RPC
OUTPUTS = [o.strip() for o in os.environ.get('IR_OUTPUTS', 'hdmi,optique,jack,usb').split(',')
           if o.strip()]
VOL_STEP = int(os.environ.get('IR_VOL_STEP', '2'))
CEC_AMP = int(os.environ.get('CEC_AMP_LA', '5'))
MSG_FILE = '/run/lsb/msg.json'
USB_DAC = '/dev/lsb_usb_dac'             # lien udev, présent si un DAC USB est branché
LABEL = {'hdmi': 'HdMi', 'optique': 'OPt', 'jack': 'JAcK', 'usb': 'USb'}

KEYS = {
    0x40404d: 'power', 0x404043: 'mute', 0x404017: 'voldown', 0x404018: 'volup',
    0x40400b: 'up', 0x40400e: 'down', 0x404010: 'left', 0x404011: 'right',
    0x40400d: 'ok', 0x40401a: 'home', 0x404045: 'menu', 0x404042: 'back',
    0x404047: 'mouse', 0x40400c: 'delete',
    **{0x404000 + n: str(n) for n in range(10)},
}
SAVED = lsb_settings.Watch('remote')
REPEATABLE = {'volup', 'voldown'}      # touche maintenue = action répétée
DEBOUNCE = 0.35                         # sinon : un appui = une action
REPEAT_GAP = 0.15
WAKE_GUARD = 4.0                        # l'appui qui réveille ne doit pas rendormir

EV_FMT = 'llHHi'
EV_SIZE = struct.calcsize(EV_FMT)
EV_MSC, MSC_SCAN = 4, 4


def log(*a):
    print(*a, flush=True)


def lms(player, params):
    body = json.dumps({'id': 1, 'method': 'slim.request',
                       'params': [player, params]}).encode()
    req = urllib.request.Request(LMS, body, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r).get('result', {})


def show(text, secs=1.5):
    """Message prioritaire sur l'afficheur de façade (4 caractères)."""
    try:
        os.makedirs(os.path.dirname(MSG_FILE), exist_ok=True)
        tmp = MSG_FILE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump({'text': text[:4], 'until': time.time() + secs}, f)
        os.replace(tmp, MSG_FILE)
    except OSError:
        pass


def cec_key(ui):
    dev = lsb_cec.Cec()
    try:
        dev.key(CEC_AMP, ui)
    finally:
        dev.close()


def outputs():
    """[(nom, MAC)] des sorties activées, dans l'ordre de IR_OUTPUTS."""
    res = []
    for name in OUTPUTS:
        conf = {}
        try:
            for line in open(f'/etc/squeezelite/{name}.conf'):
                if '=' in line and not line.lstrip().startswith('#'):
                    k, v = line.split('=', 1)
                    conf[k.strip()] = v.strip().strip('"')
        except OSError:
            continue
        if conf.get('ENABLED', '1') == '1' and conf.get('MAC'):
            res.append((name, conf['MAC']))
    return res


def present(name):
    """La sortie USB n'est pilotable que si un DAC est branché."""
    return name != 'usb' or os.path.exists(USB_DAC)


def find_receiver():
    """Active le NEC sur le récepteur meson-ir ; renvoie son /dev/input/eventN."""
    for rc in sorted(glob.glob('/sys/class/rc/rc*')):
        if '.ir/' not in os.path.realpath(rc) + '/':
            continue
        try:
            with open(f'{rc}/protocols') as f:
                if '[nec]' not in f.read():
                    with open(f'{rc}/protocols', 'w') as w:
                        w.write('nec')
                    log(f'{os.path.basename(rc)} : protocole NEC activé')
        except OSError as e:
            log('protocols :', e)
        ev = glob.glob(f'{rc}/input*/event*')
        if ev:
            return '/dev/input/' + os.path.basename(ev[0])
    return None


def slept():
    """Temps total passé en veille depuis le démarrage (s)."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


class Remote:
    def __init__(self):
        self.outs = outputs() or [('hdmi', lsb_box.HDMI)]
        self.target = 0
        self.fav = -1
        self.sleeping = None             # veille demandée, en cours

    @property
    def name(self):
        return self.outs[self.target][0]

    @property
    def mac(self):
        return self.outs[self.target][1]

    def favorites(self):
        top = lms(self.mac, ['favorites', 'items', 0, 100]).get('loop_loop', [])
        favs = []
        for i, it in enumerate(top):
            if it.get('name') == 'Radios' and it.get('hasitems') and not it.get('isaudio'):
                r = lms(self.mac, ['favorites', 'items', 0, 100, f'item_id:{i}'])
                favs = [x for x in r.get('loop_loop', []) if x.get('isaudio')] + favs
            elif it.get('isaudio') or it.get('type') == 'audio':
                favs.append(it)
        return favs

    def play_fav(self, idx):
        favs = self.favorites()
        if not favs:
            show('nOnE')
            return
        idx %= len(favs)
        self.fav = idx
        lms(self.mac, ['favorites', 'playlist', 'play', f'item_id:{favs[idx]["id"]}'])
        show(f'F{idx + 1:>3}')
        log(f'Favori {idx + 1} : {favs[idx].get("name")}')

    def mode(self):
        return lms(self.mac, ['mode', '?']).get('_mode', 'stop')

    def sleep(self):
        """Coupe la musique partout et endort la box."""
        if self.sleeping and self.sleeping.is_alive():
            return
        for name, mac in self.outs:
            if not present(name):
                continue
            try:
                lms(mac, ['stop'])
            except Exception as e:       # LMS muet : on dort quand même
                log(f'Arrêt {name} : erreur {e}')
        self.sleeping = threading.Thread(target=self._sleep, daemon=True)
        self.sleeping.start()

    @staticmethod
    def _sleep():
        # dans son propre service : une relance de lsb-ir ne coupe pas la veille
        r = subprocess.run(['systemd-run', '-q', '--collect', '--wait', '--unit=lsb-dodo',
                            '/usr/local/sbin/lsb-veille'], capture_output=True, text=True)
        if r.returncode:                 # refus : la raison est dans journalctl -t lsb-veille
            log(f'Veille impossible (code {r.returncode}) {r.stderr.strip()}')
            show('Err', 4.0)

    def action(self, key):
        if key == 'power':
            log('Touche power -> veille')
            return self.sleep()
        macs = [m for _, m in self.outs]
        if lsb_output.active() in macs:
            self.target = macs.index(lsb_output.active())
        if not present(self.name):       # DAC USB débranché : retour à la 1re sortie
            self.target = 0
            show(LABEL.get(self.name, self.name[:4]), 2.0)
            log(f'DAC USB absent, sortie pilotée : {self.name}')
            lsb_output.move(self.mac)
            if key == 'home':
                return
        m = self.mac
        if key == 'ok':
            lms(m, ['play'] if self.mode() == 'stop' else ['pause'])
        elif key == 'stop':
            lms(m, ['stop'])
        elif key == 'right':
            lms(m, ['playlist', 'index', '+1'])
        elif key == 'left':
            lms(m, ['playlist', 'index', '-1'])
        elif key == 'up':
            self.play_fav(self.fav + 1)
        elif key == 'down':
            self.play_fav(self.fav - 1 if self.fav >= 0 else -1)
        elif key.isdigit() and key != '0':
            self.play_fav(int(key) - 1)
        elif key == '0':
            lms(m, ['randomplay', 'tracks'])
            show('rAnd')
        elif key in ('volup', 'voldown'):
            sign = '+' if key == 'volup' else '-'
            step = SAVED.get().get('vol_step', VOL_STEP)
            lms(m, ['mixer', 'volume', f'{sign}{step}'])
            v = lms(m, ['mixer', 'volume', '?']).get('_volume')
            show(f'u{int(float(v)):>3}' if v is not None else 'uOL', 1.0)
        elif key == 'mute':
            if self.name == 'usb':       # pas reliée à l'ampli : muet dans LMS
                lms(m, ['mixer', 'muting', 'toggle'])
            else:
                cec_key(lsb_cec.UI_MUTE)
            show('MUtE')
        elif key == 'home':
            for _ in self.outs:
                self.target = (self.target + 1) % len(self.outs)
                if present(self.name):
                    break
            show(LABEL.get(self.name, self.name[:4]), 2.0)
            lsb_output.move(self.mac)
            log(f'Sortie pilotée : {self.name}')
        else:
            return
        log(f'Touche {key} -> {self.name}')


def main():
    remote = Remote()
    log('Sorties : ' + ', '.join(n for n, _ in remote.outs))
    while True:
        dev = find_receiver()
        if not dev:
            log('récepteur infrarouge introuvable, nouvel essai dans 10 s')
            time.sleep(10)
            continue
        log(f'Écoute de {dev}')
        last_key, last_t = None, 0.0
        total, woke = slept(), -WAKE_GUARD
        try:
            with open(dev, 'rb', buffering=0) as f:
                while True:
                    ready = select.select([f], [], [], 1.0)[0]
                    if slept() - total > 0.5:        # la box vient de se réveiller
                        total, woke = slept(), time.monotonic()
                    if not ready:
                        continue
                    d = f.read(EV_SIZE)
                    if len(d) < EV_SIZE:
                        break
                    _, _, typ, code, val = struct.unpack(EV_FMT, d)
                    if typ != EV_MSC or code != MSC_SCAN:
                        continue
                    key = KEYS.get(val & 0xffffff)
                    if not key:
                        log(f'code inconnu 0x{val & 0xffffffff:x}')
                        continue
                    key = SAVED.get().get('key_' + key, key)     # fonction choisie
                    now = time.monotonic()
                    same = key == last_key
                    gap = now - last_t
                    last_key, last_t = key, now
                    if same and gap < (REPEAT_GAP if key in REPEATABLE else DEBOUNCE):
                        continue
                    if key == 'power' and now - woke < WAKE_GUARD:
                        log('Touche power ignorée : la box vient de se réveiller')
                        continue
                    try:
                        remote.action(key)
                    except Exception as e:
                        log(f'Touche {key} : erreur {e}')
        except OSError as e:
            log('lecture :', e)
        time.sleep(2)


if __name__ == '__main__':
    sys.exit(main())
