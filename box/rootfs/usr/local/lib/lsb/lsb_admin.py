#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — accès à la page Paramètres (identifiant et mot de passe).

Comme sur un routeur : admin / lossless au départ, et un nouveau mot de passe
obligatoire à la première connexion ; d'ici là, rien d'autre n'est permis. La
musique, elle, n'en demande pas. La box ne garde qu'une empreinte (scrypt, sel
propre à la box) dans /var/lib/lsb/admin.json.

Mot de passe oublié : bouton du jack 15 s (lsb-bouton), ou en root sur la box :  python3 /usr/local/lib/lsb/lsb_admin.py --reset
"""
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time

FILE = '/var/lib/lsb/admin.json'
USER, PASSWORD = 'admin', 'lossless'        # au départ
MIN_LEN, MAX_LEN = 8, 128
IDLE_SECS = 1800                            # session fermée après 30 min sans rien faire
MAX_SESSIONS = 8
TRIES, LOCK_SECS = 5, 60                    # essais ratés, puis attente


class Refused(Exception):
    """Refus, avec la raison à afficher."""


def _hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()


class Admin:
    def __init__(self, path=FILE):
        self.path = path
        self.lock = threading.Lock()
        self.sessions = {}                  # empreinte du jeton : (dernière activité, mot de passe)
        self.fails, self.locked = 0, 0.0

    def _load(self):
        """Empreinte enregistrée, ou None : mot de passe de départ."""
        try:
            with open(self.path) as f:
                d = json.load(f)
            return {'salt': bytes.fromhex(d['salt']), 'hash': str(d['hash'])}
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError) as e:
            # fichier abîmé : ne pas rouvrir la box avec le mot de passe de départ
            print('admin.json illisible (lsb_admin.py --reset) :', e, flush=True)
            raise Refused('Mot de passe illisible sur la box')

    def _good(self, saved, password):
        if len(password) > MAX_LEN:
            return False
        if saved is None:
            return hmac.compare_digest(password.encode(), PASSWORD.encode())
        return hmac.compare_digest(_hash(password, saved['salt']), saved['hash'])

    def _check(self, saved, ok):
        """Compte les essais ratés, tous appareils confondus."""
        if ok:
            self.fails = 0
            return
        self.fails += 1
        if self.fails >= TRIES:
            self.fails, self.locked = 0, time.monotonic() + LOCK_SECS
        print('Paramètres : mot de passe refusé', flush=True)
        raise Refused('Identifiant ou mot de passe incorrect')

    def _wait(self):
        left = self.locked - time.monotonic()
        if left > 0:
            raise Refused(f'Trop d\'essais : attends {int(left) + 1} s')

    def login(self, user, password):
        with self.lock:
            self._wait()
            saved = self._load()
            good = self._good(saved, password)
            self._check(saved, good and user.strip().lower() == USER)
            token = secrets.token_urlsafe(32)
            now = time.monotonic()
            if len(self.sessions) >= MAX_SESSIONS:
                del self.sessions[min(self.sessions, key=lambda k: self.sessions[k][0])]
            self.sessions[self._key(token)] = (now, saved and saved['hash'])
            print('Paramètres : connexion', flush=True)
            return {'token': token, 'must_change': saved is None}

    @staticmethod
    def _key(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def state(self, token):
        """'ok', 'must_change' (mot de passe de départ) ou None."""
        if not token or len(token) > 100:
            return None
        key, now = self._key(token), time.monotonic()
        with self.lock:
            s = self.sessions.get(key)
            if not s:
                return None
            try:
                saved = self._load()
            except Refused:
                return None
            # mot de passe changé ou remis à zéro ailleurs : session fermée
            if now - s[0] > IDLE_SECS or s[1] != (saved and saved['hash']):
                del self.sessions[key]
                return None
            self.sessions[key] = (now, s[1])
            return 'ok' if saved else 'must_change'

    def verify(self, password):
        """Redemandé avant ce qui ouvre toute la box (mot de passe root, SSH)."""
        with self.lock:
            self._wait()
            self._check(None, self._good(self._load(), password))

    def change(self, token, old, new):
        if not MIN_LEN <= len(new) <= MAX_LEN:
            raise Refused(f'{MIN_LEN} caractères au moins')
        if new == PASSWORD:
            raise Refused('Choisis un autre mot de passe que celui de départ')
        with self.lock:
            self._wait()
            saved = self._load()
            self._check(saved, self._good(saved, old))
            salt = secrets.token_bytes(16)
            digest = _hash(new, salt)
            fd = os.open(self.path + '.tmp', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, 'w') as f:
                json.dump({'salt': salt.hex(), 'hash': digest}, f)
                f.flush()
                os.fsync(f.fileno())        # sinon, vide après une coupure de courant
            os.replace(self.path + '.tmp', self.path)
            self.sessions = {self._key(token): (time.monotonic(), digest)}   # les autres sont fermées
            print('Paramètres : mot de passe changé', flush=True)

    def logout(self, token):
        with self.lock:
            self.sessions.pop(self._key(token), None)


if __name__ == '__main__':
    if sys.argv[1:] != ['--reset']:
        sys.exit(f'usage : {sys.argv[0]} --reset')
    try:
        os.remove(FILE)
    except FileNotFoundError:
        pass
    os.sync()                               # tient même si on débranche juste après
    print(f'Mot de passe de départ remis : {USER} / {PASSWORD}')
