# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — adresse CEC de la box, lue dans l'EDID de l'ampli.

L'ampli écrit dans son EDID l'adresse physique de la prise où la box est
branchée (HDMI2 -> 2.0.0.0). Lecture directe par le câble (bus DDC) : l'EDID
de /sys/class/drm est celui que l'on force pour le son, il ne convient pas.
"""
import ctypes
import fcntl
import glob
import os

I2C_RDWR = 0x0707
I2C_M_RD = 1
DDC = 0x50
ENTETE = b'\0\xff\xff\xff\xff\xff\xff\0'


class _Msg(ctypes.Structure):
    _fields_ = [('addr', ctypes.c_uint16), ('flags', ctypes.c_uint16),
                ('len', ctypes.c_uint16), ('buf', ctypes.c_void_p)]


class _Rdwr(ctypes.Structure):
    _fields_ = [('msgs', ctypes.c_void_p), ('nmsgs', ctypes.c_uint32)]


def bus():
    """Bus DDC de la prise HDMI (/dev/i2c-N), ou None."""
    for name in glob.glob('/sys/bus/i2c/devices/i2c-*/name'):
        with open(name) as f:
            if f.read().strip() == 'DesignWare HDMI':
                return '/dev/' + name.split('/')[-2]
    return None


def _read(fd, offset, n):
    """Position et lecture en une seule transaction : sinon le pilote HDMI
    repart à l'octet 0 à chaque lecture."""
    w, r = ctypes.create_string_buffer(bytes([offset]), 1), ctypes.create_string_buffer(n)
    msgs = (_Msg * 2)(_Msg(DDC, 0, 1, ctypes.addressof(w)),
                      _Msg(DDC, I2C_M_RD, n, ctypes.addressof(r)))
    fcntl.ioctl(fd, I2C_RDWR, _Rdwr(ctypes.addressof(msgs), 2))
    return r.raw


def read():
    """256 premiers octets de l'EDID (environ 0,12 s), None si illisible."""
    try:
        dev = bus()
        if not dev:
            return None
        fd = os.open(dev, os.O_RDWR | os.O_CLOEXEC)
        try:
            return _read(fd, 0, 128) + _read(fd, 128, 128)
        finally:
            os.close(fd)
    except OSError:
        return None


def parse(d):
    """EDID -> 'a.b.c.d', None s'il est abîmé ou ne donne pas d'adresse."""
    if not d or len(d) < 256 or d[:8] != ENTETE or sum(d[:128]) % 256 or sum(d[128:256]) % 256:
        return None
    ext = d[128:256]
    if ext[0] != 2:                             # pas une extension CEA
        return None
    p, end = 4, min(ext[2], 127)
    while p < end:
        kind, n = ext[p] >> 5, ext[p] & 31
        b = ext[p + 1:min(p + 1 + n, end)]
        if kind == 3 and b[:3] == b'\x03\x0c\x00' and len(b) >= 5:      # bloc HDMI
            if b[3:5] in (b'\0\0', b'\xff\xff'):        # 0.0.0.0 = une TV, f.f.f.f = aucune
                return None
            return f'{b[3] >> 4:x}.{b[3] & 15:x}.{b[4] >> 4:x}.{b[4] & 15:x}'
        p += 1 + n
    return None


def phys_addr(tries=2):
    for _ in range(tries):
        a = parse(read())
        if a:
            return a
    return None


if __name__ == '__main__':
    print(phys_addr() or 'EDID illisible ou sans adresse')
