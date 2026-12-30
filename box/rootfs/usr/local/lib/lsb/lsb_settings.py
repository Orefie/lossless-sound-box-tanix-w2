# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — réglages modifiables depuis la page Paramètres.

lsb-api écrit /var/lib/lsb/settings.json ; lsb-display, lsb-ir et lsb-bt le relisent
dès qu'il change, sans redémarrer. Ce qui n'y est pas garde la valeur de
/etc/default/lsb-display, lsb-ir et lsb-bt. Une valeur illisible est ignorée : un
fichier abîmé n'arrête aucun service.
"""
import json
import os
import threading

FILE = '/var/lib/lsb/settings.json'
_lock = threading.Lock()

# touches modifiables ; Marche/Arrêt ne l'est pas : c'est elle qui réveille la box
KEYS = ('mute', 'volup', 'voldown', 'up', 'down', 'left', 'right', 'ok', 'home',
        'menu', 'back', 'mouse', 'delete', *'0123456789')
FREE = ('menu', 'back', 'mouse', 'delete')      # sans fonction au départ
# fonctions possibles : celles des touches d'origine, plus « stop », « power » et « none »
ACTIONS = tuple(k for k in KEYS if k not in FREE) + ('stop', 'power', 'none')


def default_action(key):
    return 'none' if key in FREE else key


def _int(low, high):
    return lambda v: type(v) is int and low <= v <= high


CHECKS = {
    'display': {'day': _int(1, 8), 'night': _int(1, 8), 'from': _int(0, 23), 'to': _int(0, 23)},
    'remote': {'vol_step': _int(1, 10),
               **{'key_' + k: (lambda v: v in ACTIONS) for k in KEYS}},
    'bluetooth': {'enabled': lambda v: type(v) is bool,
                  'name': lambda v: isinstance(v, str) and v.isprintable() and v == v.strip()
                  and 1 <= len(v) <= 32},
}


def load(part):
    """Réglages enregistrés et valables d'une partie ({} si aucun)."""
    try:
        with open(FILE) as f:
            saved = json.load(f)[part]
        return {k: v for k, v in saved.items() if k in CHECKS[part] and CHECKS[part][k](v)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def save(part, new):
    """Ajoute des réglages (None : retour à la valeur de départ). ValueError si refusés."""
    if part not in CHECKS or not isinstance(new, dict) or not new:
        raise ValueError('réglage inconnu')
    for k, v in new.items():
        if k not in CHECKS[part] or not (v is None or CHECKS[part][k](v)):
            raise ValueError(f'{k} : valeur refusée')
    with _lock:
        data = {p: load(p) for p in CHECKS}
        data[part].update(new)
        data[part] = {k: v for k, v in data[part].items() if v is not None}
        tmp = FILE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())        # sinon, vide après une coupure de courant
        os.replace(tmp, FILE)


class Watch:
    """Une partie des réglages, relue seulement quand le fichier change."""

    def __init__(self, part):
        self.part, self.stamp, self.values = part, None, {}

    def get(self):
        try:
            st = os.stat(FILE)
            stamp = (st.st_mtime_ns, st.st_ino)
        except OSError:
            stamp = 0
        if stamp != self.stamp:
            self.stamp, self.values = stamp, load(self.part)
        return self.values
