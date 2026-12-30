# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — téléphones associés à la box (page web en HTTPS).

La clé de l'API (/etc/lsb/api.key) reste réservée à l'écran de façade : elle
ne peut pas aller dans une page web, que n'importe qui peut lire. Chaque
téléphone reçoit donc son propre jeton, après accord donné sur l'écran :

  1. le téléphone demande (POST /pair, nom choisi) et reçoit un identifiant
     secret de la demande et un code à 6 chiffres ;
  2. l'écran, qui relève GET /bt, affiche le nom et le même code ;
  3. on vérifie que les codes sont les mêmes et on touche « Autoriser » ;
  4. le téléphone, qui interroge GET /pair?id=..., reçoit son jeton, une fois.

Sans écran (il ne relève plus GET /bt), le code, à 4 chiffres, s'affiche sur la
façade (lsb-display) et se tape sur le téléphone (POST /pair, id et code). Le
téléphone ne le reçoit jamais. Tous les 5 codes faux, la demande est annulée et
les suivantes attendent : 1 min, 2, 4... jusqu'à 1 h.

La box ne garde que l'empreinte SHA-256 des jetons (/var/lib/lsb/clients.json).
Une seule demande à la fois : une demande parallèle (autre appareil du réseau)
est refusée tant que la première n'a pas abouti ou expiré.
"""
import hashlib
import json
import os
import secrets
import threading
import time

FILE = '/var/lib/lsb/clients.json'
REQUEST_SECS = 120          # durée d'une demande
RESULT_SECS = 30            # réponse gardée pour le téléphone après l'accord
MIN_GAP = 3                 # s entre deux demandes
MAX_CLIENTS = 16
NAME_MAX = 40
FACADE = '/run/lsb-api/pair.json'       # code affiché par lsb-display
SCREEN_SECS = 30            # écran absent s'il n'a rien demandé depuis
TRIES = 5                   # codes faux avant d'attendre
SAVE_LAST = 3600            # « vu le » écrit au plus une fois par heure


class Refused(Exception):
    pass


def _same(a, b):
    return secrets.compare_digest(str(a).encode(), str(b).encode())


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Clients:
    def __init__(self, path=FILE, facade=FACADE):
        self.path, self.facade = path, facade
        self.screen_at = float('-inf')
        self.fails, self.locked = 0, 0.0
        self.lock = threading.Lock()
        self.req = None             # demande en cours (ou réponse pas encore lue)
        self.last_req = 0.0
        self.items = self._load()

    def _load(self):
        try:
            with open(self.path) as f:
                items = json.load(f)
            return [c for c in items if isinstance(c, dict) and
                    {'id', 'name', 'hash'} <= c.keys()]
        except (OSError, ValueError):
            return []

    def _save(self):
        tmp = self.path + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(self.items, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def _expire(self, now):
        r = self.req
        if r and now > r['until']:
            self._end()

    def _end(self):
        """Fin de la demande : le code quitte la façade."""
        if self.req and self.req['facade']:
            try:
                os.unlink(self.facade)
            except OSError:
                pass
        self.req = None

    def _show(self, code):
        tmp = self.facade + '.tmp'
        with open(tmp, 'w') as f:
            json.dump({'text': code, 'until': time.time() + REQUEST_SECS}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.facade)

    def screen_seen(self):
        self.screen_at = time.monotonic()

    # ---- côté téléphone (sans jeton) ----

    def request(self, name, can_type=False):
        """Nouvelle demande. Renvoie {"id", "code", "left"}, sans "code" s'il est
        à lire sur la façade, ou None si occupé."""
        name = ' '.join(name.split())[:NAME_MAX] or 'Téléphone'
        now = time.monotonic()
        with self.lock:
            self._expire(now)
            if self.req or now - self.last_req < MIN_GAP:
                return None
            facade = now - self.screen_at > SCREEN_SECS
            if facade and not can_type:
                raise Refused('box sans écran : code à lire sur la façade')
            if facade and now < self.locked:
                raise Refused(f'Trop de codes faux : réessaie dans {int((self.locked - now) // 60) + 1} min.')
            self.last_req = now
            self.req = {'id': secrets.token_urlsafe(24),
                        'code': f'{secrets.randbelow(10000):04d}' if facade
                        else f'{secrets.randbelow(1000000):06d}', 'facade': facade,
                        'name': name, 'until': now + REQUEST_SECS,
                        'state': 'pending', 'token': None}
            if facade:
                try:
                    self._show(self.req['code'])
                except OSError:
                    self.req = None
                    raise
                print('Association demandée, code en façade :', name, flush=True)
                return {'id': self.req['id'], 'left': REQUEST_SECS}
            print('Association demandée :', name, flush=True)
            return {'id': self.req['id'], 'code': self.req['code'], 'left': REQUEST_SECS}

    def poll(self, rid):
        """État d'une demande, avec le jeton (une seule fois) si elle est acceptée."""
        with self.lock:
            self._expire(time.monotonic())
            r = self.req
            if not r or not rid or not _same(rid, r['id']):
                return {'state': 'expired'}
            if r['state'] == 'pending':
                return {'state': 'pending', 'left': max(0, round(r['until'] - time.monotonic()))}
            self.req = None
            out = {'state': r['state']}
            if r['token']:
                out['token'] = r['token']
            return out

    def cancel(self, rid):
        with self.lock:
            if self.req and self.req['state'] == 'pending' and _same(rid, self.req['id']):
                self._end()
            return {'state': 'expired'}

    def submit(self, rid, code):
        """Code lu sur la façade : même réponse que poll(), ou 'wrong' et les essais restants."""
        now = time.monotonic()
        with self.lock:
            self._expire(now)
            r = self.req
            if not r or not r['facade'] or r['state'] != 'pending' or not _same(rid, r['id']):
                return {'state': 'expired'}
            if not _same(code, r['code']):
                self.fails += 1
                left = -self.fails % TRIES
                if not left:
                    self.locked = now + min(3600, 60 * 2 ** min(self.fails // TRIES - 1, 6))
                    print('Association annulée, codes faux :', r['name'], flush=True)
                    self._end()
                return {'state': 'wrong', 'tries': left}
            self.fails = 0
            token = self._accept(r)
            self._end()
            return {'state': 'accepted', 'token': token}

    # ---- côté écran (clé de l'API) ----

    def pending(self):
        """Demande à montrer sur l'écran : {"name", "code", "left"} ou None."""
        now = time.monotonic()
        with self.lock:
            self._expire(now)
            r = self.req
            if not r or r['facade'] or r['state'] != 'pending':
                return None
            return {'name': r['name'], 'code': r['code'], 'left': max(0, round(r['until'] - now))}

    def answer(self, code, accept):
        """Réponse de l'écran à la demande affichée (désignée par son code)."""
        now = time.monotonic()
        with self.lock:
            self._expire(now)
            r = self.req
            if not r or r['facade'] or r['state'] != 'pending' or not _same(code, r['code']):
                return False
            r['until'] = now + RESULT_SECS
            if not accept:
                r['state'] = 'refused'
                print('Association refusée :', r['name'], flush=True)
                return True
            r['state'], r['token'] = 'accepted', self._accept(r)
            return True

    def _accept(self, r):
        if len(self.items) >= MAX_CLIENTS:          # le plus ancien laisse sa place
            old = min(self.items, key=lambda c: c.get('last', 0))
            self.items.remove(old)
        token = secrets.token_urlsafe(32)
        wall = int(time.time())
        self.items.append({'id': secrets.token_hex(4), 'name': r['name'],
                           'hash': _digest(token), 'added': wall, 'last': wall})
        self._save()
        print('Association acceptée :', r['name'], flush=True)
        return token

    def revoke(self, cid):
        with self.lock:
            keep = [c for c in self.items if c['id'] != cid]
            if len(keep) == len(self.items):
                return False
            self.items = keep
            self._save()
            print('Téléphone révoqué :', cid, flush=True)
            return True

    def listing(self):
        with self.lock:
            return [{'id': c['id'], 'name': c['name'], 'added': c.get('added', 0),
                     'last': c.get('last', 0)} for c in self.items]

    # ---- contrôle d'accès ----

    def check(self, token):
        """Jeton valable : nom du téléphone ; sinon None."""
        if not token or len(token) > 100:
            return None
        h = _digest(token)
        with self.lock:
            for c in self.items:
                if secrets.compare_digest(h, c['hash']):
                    wall = int(time.time())
                    if wall - c.get('last', 0) > SAVE_LAST:
                        c['last'] = wall
                        try:
                            self._save()
                        except OSError as e:
                            print('clients.json :', e, flush=True)
                    return c['name']
        return None
