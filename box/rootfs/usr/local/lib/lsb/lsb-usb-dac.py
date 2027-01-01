#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026-2027 Orefie
"""LOSSLESS SOUND BOX — réglage de l'enceinte ou du DAC USB, avant squeezelite@usb.

Écrit /run/lsb-usb.conf, qui remplace RATES et EXTRA de usb.conf :
  - fiche /etc/squeezelite/usb.d/<vendeur>-<produit>.conf si elle existe ;
  - sinon, fréquences et format annoncés par l'appareil (/proc/asound/USBDAC/stream0).
Appareil illisible ou sans stéréo : usb.conf seul (48 kHz, 16 bits).

--voir [fichier] : affiche le réglage trouvé, sans rien écrire.
"""
import os
import re
import subprocess
import sys

CARD = '/proc/asound/USBDAC/'
CONF = '/run/lsb-usb.conf'
RATES = (44100, 48000, 88200, 96000, 176400, 192000, 352800, 384000, 705600, 768000)
FORMATS = {'S16_LE': ('16', 16), 'S24_3LE': ('24_3', 24), 'S24_LE': ('24', 24), 'S32_LE': ('32', 32)}


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ''


def rates(text):
    """« 44100, 48000 » ou « 44100 - 192000 (continuous) » -> fréquences connues."""
    n = [int(x) for x in re.findall(r'\d+', text)]
    if 'continuous' in text and len(n) == 2:
        return {r for r in RATES if n[0] <= r <= n[1]}
    return set(n) & set(RATES)


def modes(stream):
    """Réglages stéréo de la lecture : format -> (bits utiles, fréquences)."""
    play = re.search(r'^Playback:\n(.*?)(?=^Capture:|\Z)', stream, re.S | re.M)
    found = {}
    for alt in re.split(r'^ +Altset \d+\n', play.group(1), flags=re.M)[1:] if play else []:
        f = dict(re.findall(r'^ +(Format|Channels|Rates|Bits): (.+)$', alt, re.M))
        # Un même réglage peut annoncer plusieurs formats
        for name in f.get('Format', '').split():
            if name not in FORMATS or f.get('Channels') != '2':
                continue
            bits = int(f.get('Bits', FORMATS[name][1]))
            old = found.get(name, (0, set()))
            found[name] = (max(old[0], bits), old[1] | rates(f.get('Rates', '')))
    return {k: v for k, v in found.items() if v[1]}


def settings(stream):
    """RATES et EXTRA, ou '' : 24 bits d'abord, puis le plus de fréquences, puis le plus de bits."""
    found = modes(stream)
    if not found:
        return ''
    name = max(found, key=lambda k: (min(found[k][0], 24), len(found[k][1]), found[k][0]))
    # -R vLE : seules les fréquences que l'appareil refuse sont converties
    return ('RATES="%s"\nEXTRA="-a 80:4:%s:1 -R vLE"\n'
            % (','.join(map(str, sorted(found[name][1]))), FORMATS[name][0]))


def main():
    if sys.argv[1:2] == ['--voir']:
        print(settings(read(sys.argv[2] if len(sys.argv) > 2 else CARD + 'stream0')) or 'usb.conf seul')
        return
    ident = read(CARD + 'usbid').strip().replace(':', '-')
    sheet = f'/etc/squeezelite/usb.d/{ident}.conf'
    tmp = CONF + '.tmp'
    if os.path.lexists(tmp):
        os.remove(tmp)
    if ident and os.path.exists(sheet):
        os.symlink(sheet, tmp)
        text, origin = read(sheet), 'fiche'
    else:
        text, origin = settings(read(CARD + 'stream0')), 'lu dans l\'appareil'
        with open(tmp, 'w') as f:
            f.write(text)
    # Remplacé d'un coup : CONF peut être un lien vers une fiche, à ne pas écraser
    os.replace(tmp, CONF)
    got = ' '.join(re.findall(r'^(?:RATES|EXTRA)=.*', text, re.M))
    print(f'USB {ident or "inconnu"}, {origin} : {got or "usb.conf seul"}', flush=True)
    # Volume dans l'enceinte : départ au minimum, LMS envoie ensuite le sien
    if re.search(r'^EXTRA=.*-V PCM', text, re.M):
        subprocess.run(['amixer', '-q', '-c', 'USBDAC', 'sset', 'PCM', '0'], timeout=5)


if __name__ == '__main__':
    try:
        main()
    except Exception as e:          # jamais bloquant : la sortie démarre avec usb.conf
        print('Réglage USB impossible :', e, flush=True)
