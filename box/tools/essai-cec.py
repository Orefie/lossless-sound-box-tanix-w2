#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""Essai de lsb-cec.py et lsb_cec.py sans ampli : un faux noyau et un faux Denon.

  python3 box/tools/essai-cec.py       (Linux ou WSL, environ 20 s, pas besoin de /dev/cec0)
"""
import importlib.util
import json
import os
import queue
import sys
import tempfile
import threading
import time

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), '../rootfs/usr/local/lib/lsb')
sys.path.insert(0, LIB)
sys.dont_write_bytecode = True
os.environ.update(CEC_STANDBY_MIN='0.02')
import lsb_cec as K                                                   # noqa: E402
import lsb_edid as E                                                  # noqa: E402

# Configuration posée par « cec-ctl --playback » sur la box, relevée le 2026-12-23
REF = bytes.fromhex('04ffffff10000601030c0000020000004c4f53534c45535320424f5800000004'
                    '000000030000001000000000').ljust(92, b'\0')

# EDID du Denon AVR-1610, prise HDMI2, relevé le 2026-12-24
EDID = bytes.fromhex(
    '00ffffffffffff0011ee1400010101010013010380502d780a0dc9a05747982712484c200000010101010101'
    '01010101010101010101011d8018711c1620582c2500c48e2100009e011d80d0721c1620102c2580c48e2100'
    '009e000000fc0044454e4f4e2d4156414d500a20000000fd00313d0f440f000a202020202020018502033f71'
    '588514041302031112101f2006071516010e230f241d251e26350f7f073d1ec01507505f7e01570600657e00'
    '671e00835f000067030c002000b82d011d007251d01e206e285500c48e2100001e011d00bc52d01e20b82855'
    '40c48e2100001e8c0ad08a20e02d10103e9600c48e210000180000000000000000000011')


def edid_prise(ab, cd=0):
    """Le même EDID pour une autre prise, somme de contrôle refaite."""
    d = bytearray(EDID)
    i = d.index(b'\x03\x0c\x00', 128) + 3
    d[i:i + 2] = ab, cd
    d[255] = -sum(d[128:255]) & 255
    return bytes(d)


class Denon:
    def __init__(self):
        self.on, self.half, self.muet = False, 60, False       # 60 demi-dB = niveau 30
        self.nconf = 0                                          # nombre de configurations
        self.held, self.sent, self.las = None, [], bytearray(92)
        self.rx = queue.Queue()

    def ioctl(self, fd, req, buf):
        if req == K.S_PHYS_ADDR:
            self.phys = bytes(buf)
            self.nconf += 1
        elif req == K.S_LOG_ADDRS:
            self.las = bytearray(buf)
            if buf[7]:
                self.las[0:6] = b'\x04\xff\xff\xff\x10\x00'
        elif req == K.G_LOG_ADDRS:
            buf[:] = self.las
        elif req == K.S_MODE:
            assert bytes(buf) == b'\xe0\0\0\0'
        elif req == K.RECEIVE:
            m = self.rx.get()
            if isinstance(m, OSError):
                raise m
            buf[:] = K._MSG.pack(0, 0, len(m[0]), 0, 0, 0, m[0], 0, 1, m[1], 0, 0, 0, 0)
        elif req == K.TRANSMIT:
            f = list(K._MSG.unpack(buf))
            m = f[6][:f[2]]
            self.sent.append(m)
            f[9] = 0x01 if m[0] & 15 == 15 or not self.muet else 0x24
            r = self.recoit(m[1], m[2:]) if f[9] == 1 and m[0] & 15 == 5 else None
            time.sleep(0.025 * len(m))
            if f[7]:
                f[8] = 1 if r else 2
                if r:
                    f[6], f[2] = b'\x54' + r, len(r) + 1
            buf[:] = K._MSG.pack(*f)
        else:
            raise AssertionError(hex(req))

    def recoit(self, op, a):
        now = time.monotonic()
        if op == K.GIVE_POWER:
            return bytes([K.REPORT_POWER, 0 if self.on else 1])
        if op == K.GIVE_AUDIO_STATUS:
            return bytes([K.REPORT_AUDIO_STATUS, int(self.half) // 2])
        if op == K.SYSTEM_AUDIO_REQUEST:
            self.on = True
            return bytes([K.SET_SYSTEM_AUDIO, 1])
        if op == K.STANDBY:
            self.on = False
        if op == K.USER_PRESSED and a[0] in (K.UI_VOL_UP, K.UI_VOL_DOWN):
            step = 1 if self.held is None else (now - self.held) * 10
            self.half += step if a[0] == K.UI_VOL_UP else -step
            self.held = now
        if op == K.USER_RELEASED:
            self.held = None


D = Denon()
K.fcntl = type('faux', (), {'ioctl': staticmethod(D.ioctl)})
K.os = type('faux', (), {'open': staticmethod(lambda *a: 99), 'close': staticmethod(lambda fd: None),
                         'O_RDWR': 0, 'O_CLOEXEC': 0})
spec = importlib.util.spec_from_file_location('lsbcec', f'{LIB}/lsb-cec.py')
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)
tmp = tempfile.mkdtemp()
C.DEV, C.STATE, C.OVERRIDE, C.BT_FLAG = '/dev/null', f'{tmp}/etat', f'{tmp}/regl', f'{tmp}/bt'
L = {'mode': 'stop', 'vol': 25, 'cmd': []}
C.HDMI = f'{tmp}/hdmi'
C.PHYS = '9.0.0.0'                      # secours volontairement faux : l'EDID doit gagner


def cable(branche):
    with open(C.HDMI, 'w') as f:
        f.write('connected\n' if branche else 'disconnected\n')


cable(True)
D.edid = EDID
E.read = lambda: D.edid


def faux_lms(p, player=None):
    if p == ['mode', '?']:
        return {'_mode': L['mode']}
    if p == ['mixer', 'volume', '?']:
        return {'_volume': L['vol']}
    if p[:2] == ['mixer', 'volume']:
        L['vol'] = int(p[2])
    L['cmd'].append(p)
    return {}


C.lms = faux_lms
bad = 0


def verifie(quoi, ok):
    global bad
    bad += not ok
    print('OK ' if ok else 'RATÉ', quoi, flush=True)


def attend(f, secs):
    fin = time.monotonic() + secs
    while time.monotonic() < fin:
        if f():
            return True
        time.sleep(0.05)
    return bool(f())


def recu(*octets, tx=0):
    D.rx.put((bytes(octets), tx))


verifie('EDID du Denon -> 2.0.0.0', E.parse(EDID) == '2.0.0.0')
verifie('autre prise -> 1.2.0.0', E.parse(edid_prise(0x12)) == '1.2.0.0')
abime = bytearray(EDID)
abime[160] ^= 1
verifie('EDID illisible, abîmé, tronqué ou sans adresse refusé', not any(map(E.parse, (
    None, b'', EDID[:128], bytes(abime), bytes(256), b'\xff' * 256, EDID[:32] * 8,
    edid_prise(0), edid_prise(0xff, 0xff)))))
threading.Thread(target=C.main, daemon=True).start()
attend(lambda: D.las[7], 2)
verifie('configuration identique à cec-ctl', bytes(D.las) == REF and D.phys == b'\x00\x20')
time.sleep(1.2)
L['mode'] = 'play'
verifie('lecture : ampli allumé', attend(lambda: D.on and C.S.active, 3) and C.S.woke_amp)
verifie('trames d\'allumage', b'\x45\x70\x20\x00' in D.sent and b'\x4f\x82\x20\x00' in D.sent)
for code, cmd in ((0x4b, ['playlist', 'index', '+1']), (0x4c, ['playlist', 'index', '-1']),
                  (0x44, ['play']), (0x46, ['pause', '1']), (0x45, ['stop'])):
    recu(0x54, 0x44, code)
    verifie(f'touche 0x{code:02x} -> {cmd}', attend(lambda: cmd in L['cmd'], 1))
n = len(L['cmd'])
recu(0x45, 0x44, 0x44, tx=1)
time.sleep(0.2)
verifie('nos propres envois sont ignorés', len(L['cmd']) == n)
n = D.sent.count(b'\x4f\x82\x20\x00')
recu(0x0f, 0x85)
verifie('source demandée : la box répond', attend(lambda: D.sent.count(b'\x4f\x82\x20\x00') == n + 1, 1))
attend(lambda: json.load(open(C.STATE)).get('level') is not None, 5)
for v in (60, 45):
    L['vol'] = v
    but = C.Volume.to_amp(v)
    verifie(f'curseur {v} % -> niveau {but}', attend(lambda: int(D.half) // 2 == but, 9))
    time.sleep(1.5)
L['mode'] = 'stop'
verifie('arrêt : ampli en veille', attend(lambda: not D.on, 5) and b'\x45\x36' in D.sent)
attend(lambda: not C.S.active, 2)               # fin de standby()
C.S.active = True
D.rx.put(OSError(19, 'coupure simulée'))
recu(0x0f, 0x80, 0x20, 0x00, 0x10, 0x00)
verifie('écoute reprise après une coupure, autre entrée vue', attend(lambda: not C.S.active, 7))
C.S.active = True
recu(0x8f, 0x82, 0x11, 0x00)
verifie('autre source active vue', attend(lambda: not C.S.active, 1))

# Adresse automatique
def phys(ab):
    return D.phys == bytes([0, ab]) and D.las[7] == 1


D.edid, n = None, D.nconf
L['mode'] = 'play'
verifie('EDID illisible : adresse gardée, lecture normale', attend(lambda: C.S.active, 3)
        and phys(0x20) and D.nconf == n)
L['mode'] = 'stop'
time.sleep(1)
D.edid = EDID
L['mode'] = 'play'
time.sleep(1.5)
verifie('même adresse : CEC pas reconfiguré', D.nconf == n)
L['mode'] = 'stop'
time.sleep(1)
D.edid = edid_prise(0x10)                       # changé de prise sans que Linux le voie
L['mode'] = 'play'
verifie('autre prise, vue au début de la lecture', attend(lambda: C.S.active and phys(0x10), 3)
        and b'\x45\x70\x10\x00' in D.sent and b'\x4f\x82\x10\x00' in D.sent)
verifie('CEC reconfiguré une seule fois', D.nconf == n + 1)
cable(False)
time.sleep(1.2)
D.edid = edid_prise(0x30)
verifie('câble absent : rien ne change', phys(0x10))
cable(True)
verifie('autre prise, vue au rebranchement', attend(lambda: phys(0x30), 2) and D.nconf == n + 2)
D.muet = True
verifie('ampli muet : pas de réponse, pas d\'erreur', C.amp_power() is None and C.BUS.audio_status(5) is None)
print('TOUT EST BON' if not bad else f'{bad} ESSAI(S) RATÉ(S)')
sys.exit(bool(bad))
