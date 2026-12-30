# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""Pilote FD650 (afficheur 4 chiffres 7 segments) en I2C logiciel via libgpiod.

Brochage Tanix W2 (S905W2) : DATA = GPIOD_6 (ligne 30), CLK = GPIOD_7 (ligne 31)
sur gpiochip0 (« periphs-banks »).

Protocole FD650 (proche de l'I2C, MSB d'abord, ACK ignoré) :
  - commande système : START 0x48 <ctrl> STOP
      ctrl = 0x01 (affichage allumé) | luminosité << 4  (0 = niveau 8 = max, 1..7)
  - chiffre i (0..3) : START 0x68+2*i <segments> STOP
Segments (correspondance standard) : bit0=a, 1=b, 2=c, 3=d, 4=e, 5=f, 6=g, 7=point.
"""
import time
import gpiod
from gpiod.line import Direction, Value

CHIP = "/dev/gpiochip0"
DAT, CLK = 30, 31
DELAY = 5e-6
REFRESH = 30.0          # tout réécrire de temps en temps (parasite sur le fil)

H, L = Value.ACTIVE, Value.INACTIVE

# Police 7 segments : a=1 b=2 c=4 d=8 e=16 f=32 g=64
FONT = {
    ' ': 0x00, '-': 0x40, '_': 0x08, '=': 0x48, "'": 0x02, '"': 0x22, '°': 0x63,
    '0': 0x3F, '1': 0x06, '2': 0x5B, '3': 0x4F, '4': 0x66,
    '5': 0x6D, '6': 0x7D, '7': 0x07, '8': 0x7F, '9': 0x6F,
    'A': 0x77, 'b': 0x7C, 'C': 0x39, 'c': 0x58, 'd': 0x5E, 'E': 0x79, 'F': 0x71,
    'G': 0x3D, 'H': 0x76, 'h': 0x74, 'I': 0x30, 'i': 0x10, 'J': 0x1E, 'K': 0x75,
    'L': 0x38, 'M': 0x37, 'n': 0x54, 'o': 0x5C, 'O': 0x3F, 'P': 0x73, 'q': 0x67,
    'r': 0x50, 'S': 0x6D, 't': 0x78, 'U': 0x3E, 'u': 0x1C, 'V': 0x3E, 'y': 0x6E,
    'Y': 0x6E, 'Z': 0x5B,
}
# Les minuscules/majuscules absentes se replient sur l'autre casse
for k in list(FONT):
    FONT.setdefault(k.lower(), FONT[k]); FONT.setdefault(k.upper(), FONT[k])


class FD650:
    def __init__(self, chip=CHIP, dat=DAT, clk=CLK, digit_map=(0, 1, 2, 3), seg_map=None):
        self.dat, self.clk = dat, clk
        self.digit_map = digit_map          # position affichée -> registre FD650
        self.seg_map = seg_map              # bit logique -> bit physique (None = identité)
        self.sent, self.full_at = [None] * 4, 0.0   # chiffres déjà affichés
        self.req = gpiod.request_lines(
            chip, consumer="lsb-display",
            config={(dat, clk): gpiod.LineSettings(direction=Direction.OUTPUT, output_value=H)})

    def close(self):
        self.req.release()

    # --- bas niveau -------------------------------------------------------
    def _set(self, line, v):
        self.req.set_value(line, v)
        time.sleep(DELAY)

    def _start(self):
        self._set(self.dat, H); self._set(self.clk, H); self._set(self.dat, L); self._set(self.clk, L)

    def _stop(self):
        self._set(self.dat, L); self._set(self.clk, H); self._set(self.dat, H)

    def _byte(self, b):
        for i in range(7, -1, -1):
            self._set(self.dat, H if (b >> i) & 1 else L)
            self._set(self.clk, H); self._set(self.clk, L)
        self._set(self.dat, H); self._set(self.clk, H); self._set(self.clk, L)   # ACK (ignoré)

    def _cmd(self, a, b):
        self._start(); self._byte(a); self._byte(b); self._stop()

    # --- haut niveau ------------------------------------------------------
    def control(self, on=True, brightness=8):
        """brightness 1..8"""
        lvl = 0 if brightness >= 8 else max(1, brightness)
        self._cmd(0x48, (0x01 if on else 0x00) | (lvl << 4))

    def _phys(self, seg):
        if not self.seg_map:
            return seg
        return sum(1 << self.seg_map[i] for i in range(8) if seg >> i & 1)

    def raw(self, segs):
        """segs : 4 octets logiques (bit7 = point)"""
        now = time.monotonic()
        if now >= self.full_at:
            self.sent, self.full_at = [None] * 4, now + REFRESH
        for pos, s in enumerate(segs[:4]):
            if s != self.sent[pos]:         # n'envoyer que ce qui change
                self._cmd(0x68 + 2 * self.digit_map[pos], self._phys(s))
                self.sent[pos] = s

    @staticmethod
    def encode(text, colon=False):
        """Texte -> 4 octets. Un '.' après un caractère allume son point.
        colon=True allume le point du 2e chiffre (les « : » sur ces afficheurs)."""
        out = []
        for ch in text:
            if ch == '.' and out:
                out[-1] |= 0x80
            else:
                out.append(FONT.get(ch, 0x00))
        out = (out + [0, 0, 0, 0])[:4]
        if colon:
            out[1] |= 0x80
        return out

    def show(self, text, colon=False):
        self.raw(self.encode(text, colon))
