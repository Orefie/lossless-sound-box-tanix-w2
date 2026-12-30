# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — accès direct au CEC du noyau (/dev/cecN, linux/cec.h).

Module partagé par lsb-cec et lsb-ir. Aucun programme extérieur : cec-ctl
(v4l-utils) reste installé sur la box pour le diagnostic seulement.
Structures et numéros : include/uapi/linux/cec.h du noyau 6.18 (interface
stable du noyau), vérifiés par compilation sur les sources de notre noyau.
"""
import fcntl
import os
import struct


def _ioc(direction, nr, size):
    return (direction << 30) | (size << 16) | (ord('a') << 8) | nr


_W, _R, _WR = 1, 2, 3
# struct cec_msg : tx_ts, rx_ts (u64), len, timeout, sequence, flags (u32),
# msg[16], reply, rx_status, tx_status, 4 compteurs (u8), 1 octet perdu.
_MSG = struct.Struct('=QQIIII16sBBBBBBBx')
# struct cec_log_addrs : log_addr[4], masque (u16), version, nombre (u8),
# vendor_id, flags (u32), osd_name[15], primary_device_type[4],
# log_addr_type[4], all_device_types[4], features[4][12], 1 octet perdu.
_LAS = struct.Struct('=4sHBBII15s4s4s4s48sx')
S_PHYS_ADDR = _ioc(_W, 2, 2)
G_LOG_ADDRS = _ioc(_R, 3, _LAS.size)
S_LOG_ADDRS = _ioc(_WR, 4, _LAS.size)
TRANSMIT = _ioc(_WR, 5, _MSG.size)
RECEIVE = _ioc(_WR, 6, _MSG.size)
S_MODE = _ioc(_W, 9, 4)
MODE_MONITOR = 0xe0             # écoute seule : le noyau continue de répondre
TX_OK = 0x01
VENDOR_HDMI = 0x000c03          # « pas de fabricant », comme cec-ctl
VERSION_2_0 = 6
ALLOW_RC_PASSTHRU = 2
TYPE_PLAYBACK, PRIM_PLAYBACK, ALL_PLAYBACK = 3, 4, 0x10

BROADCAST = 15
# Messages
STANDBY = 0x36
USER_PRESSED, USER_RELEASED = 0x44, 0x45
SYSTEM_AUDIO_REQUEST, SET_SYSTEM_AUDIO = 0x70, 0x72
GIVE_AUDIO_STATUS, REPORT_AUDIO_STATUS = 0x71, 0x7a
ROUTING_CHANGE = 0x80
ACTIVE_SOURCE, REQUEST_ACTIVE_SOURCE = 0x82, 0x85
GIVE_POWER, REPORT_POWER = 0x8f, 0x90
POWER = {0: 'on', 1: 'standby', 2: 'to-on', 3: 'to-standby'}
# Touches (User Control)
UI_VOL_UP, UI_VOL_DOWN, UI_MUTE = 0x41, 0x42, 0x43


def phys_bytes(s):
    """'1.2.0.0' -> b'\\x12\\x00'"""
    a, b, c, d = (int(x, 16) for x in s.split('.'))
    return bytes([a << 4 | b, c << 4 | d])


def phys_str(b):
    return f'{b[0] >> 4:x}.{b[0] & 15:x}.{b[1] >> 4:x}.{b[1] & 15:x}'


class Cec:
    """Un accès au bus. Utilisable par plusieurs fils : le noyau met les
    messages en file, et une attente de réponse ne bloque pas les autres."""

    def __init__(self, dev='/dev/cec0'):
        self.fd = os.open(dev, os.O_RDWR | os.O_CLOEXEC)

    def close(self):
        os.close(self.fd)

    def log_addr(self):
        """Adresse logique de la box, None si elle n'en a pas."""
        buf = bytearray(_LAS.size)
        fcntl.ioctl(self.fd, G_LOG_ADDRS, buf)
        f = _LAS.unpack(buf)
        return f[0][0] if f[1] and f[3] else None

    def configure(self, phys, osd):
        """Déclare la box comme lecteur ; renvoie son adresse logique ou None."""
        fcntl.ioctl(self.fd, S_LOG_ADDRS, bytearray(_LAS.size))     # libère l'ancienne
        fcntl.ioctl(self.fd, S_PHYS_ADDR,
                    struct.pack('=H', int.from_bytes(phys_bytes(phys), 'big')))
        name = osd.encode('ascii', 'replace')[:14]
        fcntl.ioctl(self.fd, S_LOG_ADDRS, bytearray(_LAS.pack(
            b'', 0, VERSION_2_0, 1, VENDOR_HDMI, ALLOW_RC_PASSTHRU, name,
            bytes([PRIM_PLAYBACK]), bytes([TYPE_PLAYBACK]), bytes([ALL_PLAYBACK]), b'')))
        return self.log_addr()

    def transmit(self, dest, data, reply=0, timeout=1000):
        """Envoie un message. None = pas reçu par le destinataire ; sinon la
        réponse attendue (en-tête compris), ou b'' si aucune n'est demandée.

        Avec `reply`, vérifier l'octet 1 : sans réponse, c'est notre propre
        message qui revient."""
        try:
            la = self.log_addr()
            if la is None:
                return None
            msg = bytes([la << 4 | dest]) + bytes(data)
            buf = bytearray(_MSG.pack(0, 0, len(msg), timeout if reply else 0, 0, 0,
                                      msg, reply, 0, 0, 0, 0, 0, 0))
            fcntl.ioctl(self.fd, TRANSMIT, buf)
        except OSError:
            return None
        f = _MSG.unpack(buf)
        if not f[9] & TX_OK:
            return None
        return f[6][:f[2]] if reply else b''

    def ask(self, dest, op, reply):
        """Question à un appareil : opérandes de la réponse, ou None."""
        r = self.transmit(dest, [op], reply)
        return r[2:] if r and len(r) >= 3 and r[1] == reply else None

    def power(self, dest):
        r = self.ask(dest, GIVE_POWER, REPORT_POWER)
        return POWER.get(r[0], '?') if r else None

    def audio_status(self, dest):
        r = self.ask(dest, GIVE_AUDIO_STATUS, REPORT_AUDIO_STATUS)
        return r[0] & 0x7f if r else None

    def key(self, dest, ui):
        ok = self.transmit(dest, [USER_PRESSED, ui]) is not None
        self.transmit(dest, [USER_RELEASED])
        return ok

    def listen(self):
        """Écoute seule : produit (émetteur, destinataire, message) sans fin."""
        fcntl.ioctl(self.fd, S_MODE, struct.pack('=I', MODE_MONITOR))
        while True:
            buf = bytearray(_MSG.size)
            fcntl.ioctl(self.fd, RECEIVE, buf)
            f = _MSG.unpack(buf)
            if f[9] or not f[2]:                # nos propres envois
                continue
            yield f[6][0] >> 4, f[6][0] & 15, f[6][1:f[2]]
