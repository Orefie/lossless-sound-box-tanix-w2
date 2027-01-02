#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — API de réglages pour l'écran de façade.

LMS ne connaît ni le Bluetooth ni le système : ce petit serveur HTTP expose une
liste FERMÉE d'actions, protégées par une clé (en-tête X-LSB-Key) commune à la
box (/etc/lsb/api.key) et à l'écran (facade/main/box_key.h, hors dépôt).

  GET  /bt   -> {"pairing": s, "devices": [{mac, name, connected, playing, codec}],
                 "now": null | {mac, device, source, title, artist, album, status,
                                position, duration, bits,
                                art},     (change avec la pochette ; "" : aucune)
                 "output": sortie du son Bluetooth (MAC du lecteur LMS),
                 "source": "bt" | "lms" (choisie ; sur "lms", radio Bluetooth éteinte),
                 "switch": null | "bt" | "lms" (bascule en cours),
                 "notice": message à afficher, ou ""}
  POST /bt   <- {"action": "pair" | "pair_stop"}
             <- {"action": "use_bt" | "use_lms"}   (source, en tâche de fond ;
                 use_bt : "mac" de l'appareil voulu, sinon le dernier choisi)
             <- {"action": "disconnect" | "forget" | "play" | "pause" | "next"
                           | "previous", "mac": "AA:BB:..."}
             <- {"action": "media", "mac", "title", "artist", "album", "image" (http),
                 "state": "playing" | "paused", "position", "duration"}   (Home Assistant :
                 morceau d'un appareil qui n'annonce rien, comme l'Echo ; "title" vide :
                 oublié ; à répéter, gardé EXT_SECS)
             -> même réponse que GET
  GET  /bt/cover?px=640 -> image/jpeg de la pochette en cours ; 404 si aucune
  GET  /system -> {temp, uptime, mem_used, mem_total, disk_free, disk_total,
                   wifi, lms, os, kernel,   (°C, s, Mo, dBm ; null si inconnu)
                   wake_macs}               (adresses à réveiller par paquet magique)
  POST /system <- {"action": "reboot" | "poweroff" | "sleep"}
                  (sleep : musique coupée, box endormie ; 400 si le réveil n'est pas prêt)
  POST /output <- {"player": MAC du lecteur LMS} : la musique passe sur cette sortie
  GET  /output -> {"player": sortie en service, "available": [sorties présentes]}
  GET  /audio  -> {amp_on, level, vol_max (dB), standby_min, wake}
  POST /audio  <- {"vol_max": -40..-10, "standby_min": 0..240, "wake": bool}
                  (un ou plusieurs ; appliqués à chaud par lsb-cec)
  GET  /radio  -> {"mine": [{name, url, logo}]}  (dossier « Radios » des favoris LMS)
  POST /radio  <- {"action": "add", "name": ..., "url": ..., "logo": ...}
               <- {"action": "remove", "url": ...}            -> même réponse que GET
               (une radio retirée puis remise retrouve son nom, son logo et sa place)
  GET  /radio/search?q=fip -> {"results": [{name, url, logo, info, mine}]}
               (annuaire Radio Browser, par popularité ; info : « AAC 192 kb/s · FR »)
  GET  /radio/logo?u=<logo>&px=144 -> image/jpeg px x px sur fond de l'écran
                                   (&fill=1 : image recadrée en carré, sans marge : pochettes)
  GET  /radio/cover?player=<MAC>&px=640 -> image/jpeg de la radio en cours sur ce lecteur :
               pochette du morceau si la radio l'envoie, sinon son logo ; 404 si aucun
  GET  /radio/now?player=<MAC> -> {"name", "url"} : nom court de cette radio (« Mes radios »,
               sinon celui qu'elle annonce) et adresse de son favori ; "" si inconnu
  GET  /fav    -> {"items": [{name, url, image, type}]}  (favoris LMS hors dossier « Radios »)
  POST /fav    <- {"action": "add", "name": ..., "url": ..., "image": ...}
               <- {"action": "remove", "url": ...}            -> même réponse que GET
               (logo : adresse http(s) ou chemin LMS ; gardé en cache ; 404 si illisible)

Page web pour téléphones (Android) : même service en HTTP (port 80, rien à
installer) et en HTTPS (port 443, certificat fait par la box : lsb-cert.sh, avant
le démarrage ; pour l'appli installable). Sur le port 9080, sans clé :
  GET  /            -> page pour préparer le téléphone au HTTPS (setup.html)
  GET  /lsb-ca.crt  -> autorité de la box, à installer sur le téléphone
Sur 80 et 443, il sert la page
(/usr/local/share/lsb/web) et les routes ci-dessus, avec un jeton par téléphone
(en-tête X-LSB-Token) obtenu après accord sur l'écran (voir lsb_clients.py) :
  POST /pair   <- {"name": ...} -> {"id", "code", "left"}   (409 : demande en cours)
               <- {"name", "facade": true} -> sans "code" si la box n'a pas d'écran : il est en façade
               <- {"id", "code"} -> {"state": "accepted", "token"} | {"state": "wrong", "tries"}
               <- {"id", "cancel": true}
  GET  /pair?id=<id> -> {"state": "pending" | "accepted" | "refused" | "expired",
                         "token" (une fois, si acceptée), "left"}
  POST /lms/jsonrpc.js, GET /lms/music/..., /lms/imageproxy/... -> relayés vers
       LMS (127.0.0.1:9000) : la page n'appelle qu'une adresse, en HTTPS
Réservé à l'écran (clé) :
  GET  /bt   -> en plus : "client": null | {name, code, left} (demande à afficher)
  GET  /clients -> {"clients": [{id, name, added, last}], "request": idem}
  POST /clients <- {"action": "accept" | "refuse", "code": ...}
                <- {"action": "revoke", "id": ...}            -> même réponse que GET

Page Paramètres (/parametres.html, sans association : identifiant et mot de passe,
voir lsb_admin.py), en HTTPS seulement, jeton dans l'en-tête X-LSB-Admin :
  POST /admin <- {"action": "login", "user", "password"} -> {"token", "must_change"}
              <- {"action": "password", "old", "new"} | {"action": "logout"}  -> {}
  GET  /settings -> {"display": {day, night, from, to},
                     "remote": {vol_step, key_<touche>: fonction}, "actions": [...],
                     "bluetooth": {enabled, name}}
  POST /settings <- {"display": {...}}, {"remote": {...}}...   (null : valeur de départ)
  GET  /config, POST /config : réseau, nom et NAS, transmis à lsb-config.py
               {"op": "rescan"} : analyse de la musique par LMS
  GET  /backup -> réglages à garder (ni réseau, ni NAS, ni mot de passe) ; POST : les remettre
  et les routes ci-dessus, /clients compris, une fois le mot de passe de départ changé

Serveur multi-tâche : une recherche (Internet, ~1 s) ne bloque pas l'écran ;
les autres routes (D-Bus, Bluetooth) restent traitées une à une.
"""
import hashlib
import hmac
import html
import io
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import dbus

import lsb_admin
import lsb_box
import lsb_clients
import lsb_output
import lsb_settings

PORT = int(os.environ.get('LSB_API_PORT', '9080'))
KEY_FILE = '/etc/lsb/api.key'
HTTPS_PORT = int(os.environ.get('LSB_HTTPS_PORT', '443'))
HTTP_PORT = int(os.environ.get('LSB_HTTP_PORT', '80'))
TLS_CERT = '/etc/lsb/tls/cert.pem'
TLS_KEY = '/etc/lsb/tls/key.pem'
TLS_CA = '/etc/lsb/tls/ca.crt'          # public : téléchargé par les téléphones
WEB_DIR = '/usr/local/share/lsb/web'
# pages autorisées à afficher la page web dans un cadre (Home Assistant) :
# /etc/default/lsb-api
FRAME_ANCESTORS = os.environ.get('LSB_FRAME_ANCESTORS', "'self'")
MIME = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
        '.css': 'text/css; charset=utf-8', '.json': 'application/json',
        '.webmanifest': 'application/manifest+json', '.svg': 'image/svg+xml',
        '.png': 'image/png', '.jpg': 'image/jpeg', '.ico': 'image/x-icon',
        '.woff2': 'font/woff2', '.ttf': 'font/ttf'}
LMS_URL = lsb_box.LMS_URL


def signed(path, body):
    """Nom de la box dans le titre des pages et dans l'appli installée : sans lui, Chrome
    montre deux box sous le même nom. « LSB » est le nom par défaut : rien à changer."""
    name, full = lsb_box.NOM, f'{lsb_box.NOM} – LOSSLESS SOUND BOX'
    if name == 'LSB':
        return body
    if path.endswith('.html'):
        return body.replace(b'<title>LOSSLESS SOUND BOX', f'<title>{html.escape(full)}'.encode(), 1)
    if path.endswith('.webmanifest'):
        # « id » inchangé : les applis déjà installées restent les mêmes
        return json.dumps({**json.loads(body), 'name': full, 'short_name': name}, ensure_ascii=False).encode()
    return body

LMS_GET = ('/music/', '/imageproxy/')      # images (pochettes, logos)
LMS_MAX = 8 * 1024 * 1024
VEILLE = '/usr/local/sbin/lsb-veille'
PAIRING = '/run/lsb-bt/pairing'
BT_PLAYING = '/run/lsb-bt/playing'
BT_SOURCE = lsb_output.BT_SOURCE
BT_LAST = lsb_output.BT_LAST              # appareil choisi
NOTICE_SECS = 10
UUID_AVRCP = '0000110c-0000-1000-8000-00805f9b34fb'      # télécommande
UUID_A2DP = '0000110a-0000-1000-8000-00805f9b34fb'       # son
ADAPTER = '/org/bluez/hci0'
DEVICE = 'org.bluez.Device1'
PCM = 'org.bluealsa.PCM1'
CONTROL = 'org.bluez.MediaControl1'
MEDIA = 'org.bluez.MediaPlayer1'
OM = 'org.freedesktop.DBus.ObjectManager'
BODY_MAX = 4096
AUDIO_FILE = '/var/lib/lsb/audio.json'
AP_FILE = '/run/lsb/ap.json'               # point d'accès LSB-Setup ouvert (lsb-netsetup)
AP_NET = '10.42.0.'
CONFIG_SOCK = '/run/lsb-config/sock'
CEC_STATE = '/run/lsb-cec/state.json'
DB0 = 80                # Denon : niveau CEC = dB + 80
RADIO_DIR = 'Radios'    # dossier des favoris LMS (aussi lu par lsb-ir)
RB_SEARCH = 'https://all.api.radio-browser.info/json/stations/search'
UA = 'LOSSLESS-SOUND-BOX/1.0'
RADIO_GONE = '/var/lib/lsb/radios-retirees.json'
LOGO_CACHE = '/var/cache/lsb/logos'
LOGO_BG = (0x1E, 0x25, 0x2C)        # COL_PANEL de l'écran
LOGO_MAX = 2 * 1024 * 1024
LOGO_ZOOM = 2.5                 # grande image : un petit logo n'est pas agrandi au-delà
LOGO_RETRY = 24 * 3600            # logo introuvable : nouvel essai le lendemain
API_LOCK = threading.Lock()         # routes D-Bus / Bluetooth : une à la fois
RADIO_LOCK = threading.Lock()       # modifications des favoris
FOUND_LOGOS = {}                    # dernière recherche : adresse -> logo
EXT_SECS = 180                      # morceau donné par Home Assistant : oublié sans nouvelles


class BadRequest(Exception):
    pass


class Unavailable(Exception):
    pass


def objects(service, path, bus=None):
    bus = bus or dbus.SystemBus()
    try:
        return dbus.Interface(bus.get_object(service, path),
                              OM).GetManagedObjects(timeout=3)
    except dbus.DBusException as e:
        print(service, ':', e, flush=True)
        return {}


def paired(objs):
    return {str(p[DEVICE]['Address']): (path, p[DEVICE])
            for path, p in objs.items()
            if DEVICE in p and p[DEVICE].get('Paired')}


def pairing_left():
    """Secondes restantes de la fenêtre d'appairage (0 = fermée)."""
    try:
        with open(PAIRING) as f:
            return max(0, round(float(f.read()) - time.monotonic()))
    except (OSError, ValueError):
        return 0


def player_of(objs, dev):
    """Lecteur actif (AVRCP) de l'appareil : (chemin, propriétés) ou (None, {})."""
    path = objs.get(dev, {}).get(CONTROL, {}).get('Player')
    if path and MEDIA in objs.get(path, {}):
        return path, objs[path][MEDIA]
    return None, {}


def seconds(ms):
    ms = int(ms)
    return ms // 1000 if ms < 0xffffffff else 0      # 0xffffffff = inconnu


class External:
    """Morceau donné par Home Assistant, pour un appareil qui n'annonce rien (Echo)."""

    def __init__(self):
        self.now = None         # remplacé en bloc : lu sans verrou par bt_cover()
        self.jpg = (None, b'')  # dernière pochette préparée : ((adresse, taille), image)

    def set(self, req):
        mac = text(req, 'mac', 17)
        new = {k: text(req, k, n) for k, n in
               (('title', 300), ('artist', 300), ('album', 300), ('image', 1000))}
        new['state'] = req.get('state')
        for k in ('position', 'duration'):
            new[k] = req.get(k, 0)
            if type(new[k]) not in (int, float) or not 0 <= new[k] < 1e6:
                raise BadRequest(f'{k} invalide')
        if new['title'] and new['state'] not in ('playing', 'paused'):
            raise BadRequest('état invalide')
        if new['image'] and not new['image'].startswith(('http://', 'https://')):
            raise BadRequest('image invalide')
        if mac not in paired(objects('org.bluez', '/')):
            raise BadRequest('appareil inconnu')
        self.now = {**new, 'mac': mac, 'at': time.monotonic()} if new['title'] else None

    def get(self, mac=None):
        """Morceau encore valable, de cet appareil (None : n'importe lequel)."""
        now = self.now
        if now and time.monotonic() - now['at'] < EXT_SECS and mac in (None, now['mac']):
            return now
        return None

    def assume(self, mac, action):
        """Ordre envoyé à l'appareil : état montré tout de suite, Home Assistant confirmera."""
        now, state = self.get(mac), {'play': 'playing', 'pause': 'paused'}.get(action)
        if now and state and state != now['state']:
            self.now = {**now, 'state': state, 'position': self.position(now), 'at': time.monotonic()}

    @staticmethod
    def position(ext):
        pos = ext['position'] + (time.monotonic() - ext['at'] if ext['state'] == 'playing' else 0)
        return min(pos, ext['duration']) if ext['duration'] else pos

    def fill(self, now):
        """Complète ce que l'appareil a annoncé ; rien à faire s'il donne un titre."""
        ext = None if now['title'] else self.get(now['mac'])
        if not ext:
            return
        now.update(title=ext['title'], artist=ext['artist'], album=ext['album'],
                   status=ext['state'], position=int(self.position(ext)), duration=int(ext['duration']),
                   art=hashlib.sha1(ext['image'].encode()).hexdigest()[:8] if ext['image'] else '')

    def cover(self, px):
        """Pochette en JPEG px x px ; None si aucune, exception si illisible (à réessayer)."""
        ext = self.get()
        if not ext or not ext['image']:
            return None
        key = (ext['image'], max(32, min(640, px)))
        if self.jpg[0] != key:
            self.jpg = (key, to_jpeg(fetch_image(key[0], 4), key[1], key[1]))
        return self.jpg[1]


EXTERNAL = External()


def bt_status():
    chosen = os.path.exists(BT_SOURCE)      # source LSB : un appareil qui joue est muet
    streams = {}
    for p in objects('org.bluealsa', '/org/bluealsa').values():
        if PCM in p:
            p = p[PCM]
            rate = int(p.get('Rate', p.get('Sampling', 0)))
            txt = str(p.get('Codec', '')).replace('-', ' ')
            if rate:
                txt += f' {rate / 1000:g} kHz'.replace('.', ',')
            # Format bluealsa : octet de poids faible = bits par échantillon
            streams[str(p['Device'])] = (chosen and bool(p.get('Running')), txt,
                                         int(p.get('Format', 0)) & 0xff)
    devs, now = [], None
    objs = objects('org.bluez', '/')
    for mac, (path, p) in paired(objs).items():
        playing, codec, bits = streams.get(str(path), (False, '', 0))
        media = player_of(objs, path)[1]
        if chosen and p.get('Connected') and (playing or (media and not now)):
            track = media.get('Track', {})
            now = {'mac': mac, 'device': str(p.get('Alias', mac)),
                   'source': str(media.get('Name', '')).replace('\u00a0', ' '),
                   'title': str(track.get('Title', '')),
                   'artist': str(track.get('Artist', '')),
                   'album': str(track.get('Album', '')),
                   'status': str(media.get('Status', '')),
                   'position': seconds(media.get('Position', 0)),
                   'duration': seconds(track.get('Duration', 0)),
                   'bits': bits, 'art': ''}
            EXTERNAL.fill(now)
        devs.append({'mac': mac, 'name': str(p.get('Alias', mac)),
                     'connected': bool(p.get('Connected')),
                     'playing': playing, 'codec': codec})
    devs.sort(key=lambda d: (not d['connected'], d['name'].lower()))
    return {'source': 'bt' if chosen else 'lms', 'pairing': pairing_left(), 'devices': devs, 'now': now,
            'output': lsb_output.bluetooth(), 'switch': SWITCH.to, 'notice': SWITCH.message()}


class Superseded(Exception):
    pass


class Switch:
    """Bascule de la box entre LMS et un appareil Bluetooth.

    Plusieurs secondes (connexion, flux à arrêter) : fait dans un fil, avec sa
    propre connexion D-Bus ; l'écran suit l'avancement dans GET /bt. Un nouvel
    ordre remplace celui en cours."""

    def __init__(self):
        self.lock = threading.Lock()
        self.to = None
        self.mac = ''               # appareil demandé
        self.order = 0
        self.notice, self.notice_end = '', 0.0

    def message(self):
        return self.notice if time.monotonic() < self.notice_end else ''

    def start(self, to, mac=''):
        with self.lock:
            if self.to == to and self.mac == mac:
                return
            self.mac = mac
            self.to, self.notice_end = to, 0.0
            self.order += 1
            order = self.order
        threading.Thread(target=self.run, args=(to, order), daemon=True).start()

    def run(self, to, order):
        bus, msg = None, ''
        try:
            bus = dbus.SystemBus(private=True)
            msg = (self.to_bt if to == 'bt' else self.to_lms)(bus, order) or ''
        except Superseded:
            return
        except Exception as e:
            print('bascule ratée :', e, flush=True)
            msg = 'La bascule a échoué'
        finally:
            if bus:
                bus.close()
            with self.lock:
                if self.order == order:
                    self.to = None
                    self.notice, self.notice_end = msg, time.monotonic() + NOTICE_SECS
        print(f'Bascule vers {to} : {msg or "OK"}', flush=True)

    def wait(self, order, secs, ready):
        """Attend que ready() réponde ; None si rien au bout de secs."""
        end = time.monotonic() + secs
        while True:
            if self.order != order:
                raise Superseded
            r = ready()
            if r or time.monotonic() >= end:
                return r or None
            time.sleep(0.25)

    def to_bt(self, bus, order):
        devs = paired(objects('org.bluez', '/', bus))
        if not devs:
            return 'Aucun appareil Bluetooth appairé'
        mac = next((m for m in (self.mac, read(BT_LAST)) if m in devs), next(iter(devs)))
        if read(BT_LAST) != mac:
            with open(BT_LAST, 'w') as f:
                f.write(mac)
        choose_bt(True)                     # lsb-bt allume la radio, écarte les autres appareils
        now = lambda: objects('org.bluez', '/', bus)
        if not self.wait(order, 5, lambda: now()[ADAPTER]['org.bluez.Adapter1'].get('Powered')):
            choose_bt(False)
            return 'Le Bluetooth ne démarre pas'
        self.wait(order, 5, lambda: not any(
            d.get('Connected') for m, (_, d) in paired(now()).items() if m != mac))
        path, p = paired(now())[mac]
        name = str(p.get('Alias', mac))
        if not self.has_audio(bus, path):
            try:
                self.connect(bus, order, path, p)
            except dbus.DBusException as e:
                print('connexion :', e, flush=True)
                choose_bt(False)
                return f'{name} ne répond pas'
            if not self.has_audio(bus, path):
                choose_bt(False)
                return f'Pas de son venant de {name}'
        player = self.wait(order, 6, lambda: player_of(
            objects('org.bluez', '/', bus), path)[0])
        if player and not os.path.exists(BT_PLAYING):
            try:
                dbus.Interface(bus.get_object('org.bluez', player),
                               MEDIA).Play(timeout=3)
            except dbus.DBusException as e:
                print('lecture :', e, flush=True)
        if not self.wait(order, 8, lambda: os.path.exists(BT_PLAYING)):
            return f'Lance la lecture sur {name}'

    @staticmethod
    def has_audio(bus, path):
        """Liaison son ouverte (flux en cours ou non)."""
        return any(PCM in p and p[PCM]['Device'] == path for p in
                   objects('org.bluealsa', '/org/bluealsa', bus).values())

    def connect(self, bus, order, path, props):
        """Connecte la télécommande (AVRCP) et laisse l'appareil ouvrir le son.

        Si la box ouvre le son elle-même (aptX), le téléphone change aussitôt de
        codec (aptX HD) et bluealsa perd les deux : connecté, mais muet."""
        dev = dbus.Interface(bus.get_object('org.bluez', path), DEVICE)
        audio = lambda: self.has_audio(bus, path)
        if props.get('Connected'):
            if self.wait(order, 3, audio):      # connexion toute récente ?
                return
            dev.Disconnect(timeout=5)           # liaison muette : repartir de zéro
            self.wait(order, 5, lambda: not paired(objects('org.bluez', '/', bus))
                      .get(str(props['Address']), (0, {}))[1].get('Connected'))
            time.sleep(2)
        if UUID_AVRCP in props.get('UUIDs', []):
            try:
                dev.ConnectProfile(UUID_AVRCP, timeout=15)
            except dbus.DBusException as e:     # refusée : tenter le son seul
                print('télécommande :', e, flush=True)
            if self.wait(order, 8, audio):
                return
        dev.ConnectProfile(UUID_A2DP, timeout=15)
        self.wait(order, 4, audio)

    def to_lms(self, bus, order):
        playing = os.path.exists(BT_PLAYING)
        choose_bt(False)                    # lsb-bt met l'appareil en pause et coupe son son
        if playing:
            if not self.wait(order, 8, lambda: not os.path.exists(BT_PLAYING)):
                return 'Le Bluetooth ne libère pas la sortie'
            # bluealsa-aplay ferme la carte juste après : trop tôt, Squeezelite la
            # trouverait occupée et ne réessaierait que 5 s plus tard
            time.sleep(1)
        player = lsb_output.current()       # celle qui jouait avant le Bluetooth
        st = lms(player, 'status', '-', 1)
        if not st.get('playlist_tracks'):
            return 'Rien à reprendre dans LMS'
        if st.get('mode') == 'play':        # sinon le morceau repartirait du début
            return
        pos = float(st.get('time') or 0)
        if pos > 1 and st.get('can_seek'):
            # éteint par lsb-bt : « play » seul recommencerait le morceau
            lms(player, 'playlist', 'index', st['playlist_cur_index'], 0, 0,
                {'timeOffset': pos})
        else:
            lms(player, 'play')


SWITCH = Switch()


def choose_bt(on):
    """Source choisie : Bluetooth ou LSB (lsb-bt l'applique)."""
    signal_bt('WINCH' if on else 'HUP')


def signal_bt(sig):
    subprocess.run(['systemctl', 'kill', '-s', sig, '--kill-whom=main',
                    'lsb-bt.service'], check=True, timeout=5)
    time.sleep(0.3)         # laisse lsb-bt écrire son état


def bt_enabled():
    return lsb_settings.load('bluetooth').get('enabled', True)


def bt_action(req):
    action = req.get('action')
    if action == 'media':
        return EXTERNAL.set(req)        # à chaque morceau : pas de ligne au journal
    if action in ('pair', 'use_bt') and not bt_enabled():
        raise BadRequest('Bluetooth coupé dans les Paramètres')
    if action == 'pair':
        signal_bt('USR1')
    elif action == 'pair_stop':
        signal_bt('USR2')
    elif action in ('use_bt', 'use_lms'):
        mac = req.get('mac') or ''
        if action == 'use_bt' and mac and mac not in paired(objects('org.bluez', '/')):
            raise BadRequest('appareil inconnu')
        SWITCH.start(action[4:], mac)
    elif action in ('disconnect', 'forget', 'play', 'pause', 'next', 'previous'):
        objs = objects('org.bluez', '/')
        dev = paired(objs).get(req.get('mac'))
        if not dev:
            raise BadRequest('appareil inconnu')
        bus = dbus.SystemBus()
        if action == 'disconnect':
            dbus.Interface(bus.get_object('org.bluez', dev[0]),
                           DEVICE).Disconnect(timeout=3)
        elif action != 'forget':
            player = player_of(objs, dev[0])[0]
            if not player:
                raise BadRequest('appareil sans commande de lecture')
            getattr(dbus.Interface(bus.get_object('org.bluez', player), MEDIA),
                    action.capitalize())(timeout=3)
            EXTERNAL.assume(req['mac'], action)
        else:
            dbus.Interface(bus.get_object('org.bluez', ADAPTER),
                           'org.bluez.Adapter1').RemoveDevice(dev[0], timeout=3)
    else:
        raise BadRequest('action inconnue')
    print('Bluetooth :', action, req.get('mac', ''), flush=True)


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ''


def lms(player, *params):
    body = json.dumps({'id': 1, 'method': 'slim.request',
                       'params': [player, list(params)]}).encode()
    req = urllib.request.Request(LMS_URL + '/jsonrpc.js', body,
                                 {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=2) as r:
        return json.load(r)['result']


def lms_version():
    try:
        return lms('', 'version', '?')['_version']
    except (OSError, ValueError, KeyError):
        return None


def wifi_signal():
    """Signal en dBm, None si déconnecté (/proc/net/wireless : ancienne interface, alerte du noyau)"""
    try:
        r = subprocess.run(['iw', 'dev', 'wlan0', 'link'], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r'signal: (-?\d+)', r.stdout)
    return int(m.group(1)) if m else None


def sys_status():
    temp = read('/sys/class/thermal/thermal_zone0/temp').strip()
    mem = {k: int(v.split()[0]) // 1024 for k, v in
           (ln.split(':', 1) for ln in read('/proc/meminfo').splitlines())}
    disk = os.statvfs('/')
    wifi = wifi_signal()
    name = dict(ln.split('=', 1) for ln in
                read('/etc/os-release').splitlines() if '=' in ln)
    return {'temp': round(int(temp) / 1000) if temp else None,
            'uptime': int(time.clock_gettime(time.CLOCK_BOOTTIME)),
            'mem_used': mem['MemTotal'] - mem['MemAvailable'],
            'mem_total': mem['MemTotal'],
            'disk_free': disk.f_bavail * disk.f_frsize >> 20,
            'disk_total': disk.f_blocks * disk.f_frsize >> 20,
            'wifi': wifi, 'lms': lms_version(),
            'os': name.get('PRETTY_NAME', '').strip('"'),
            'kernel': os.uname().release,
            'wake_macs': [m for m in (read(f'/sys/class/net/{i}/address').strip()
                                      for i in ('eth0', 'wlan0')) if m]}


def go_to_sleep():
    """Comme la touche Marche/Arrêt : coupe la musique, puis endort la box."""
    # par systemd : ce service-ci n'a pas les droits de lsb-veille
    r = subprocess.run(['systemd-run', '-q', '--collect', '--wait', VEILLE, '--verif'],
                       capture_output=True, timeout=10)
    if r.returncode:                    # raison : journalctl -t lsb-veille
        raise BadRequest('veille impossible')
    try:
        for mac in lsb_output.players():
            lms(mac, 'stop')
    except (OSError, ValueError, KeyError) as e:    # LMS muet : on dort quand même
        print('arrêt de la musique :', e, flush=True)
    # même service que lsb-ir (une seule veille à la fois) ; la réponse part avant
    subprocess.run(['systemd-run', '-q', '--collect', '--no-block', '--unit=lsb-dodo',
                    '-p', 'ExecStartPre=/bin/sleep 1', VEILLE], check=True, timeout=5)


def updating():
    r = subprocess.run(['systemctl', 'is-active', 'lsb-maj'], capture_output=True, text=True, timeout=5)
    return r.stdout.strip() in ('active', 'activating')


def sys_action(req):
    if req.get('action') == 'sleep':
        if updating():
            raise BadRequest('mise à jour en cours : attends la fin')
        print('Système : sleep', flush=True)
        return go_to_sleep()
    method = {'reboot': 'Reboot', 'poweroff': 'PowerOff'}.get(req.get('action'))
    if not method:
        raise BadRequest('action inconnue')
    if updating():
        raise BadRequest('mise à jour en cours : attends la fin')
    print('Système :', req['action'], flush=True)
    logind = dbus.Interface(dbus.SystemBus().get_object(
        'org.freedesktop.login1', '/org/freedesktop/login1'),
        'org.freedesktop.login1.Manager')
    getattr(logind, method)(False, timeout=5)


def audio_saved():
    try:
        return dict(json.loads(read(AUDIO_FILE) or '{}'))
    except (ValueError, TypeError):
        return {}


def audio_status():
    try:
        st = json.loads(read(CEC_STATE))
    except ValueError:
        raise Unavailable('lsb-cec arrêté')
    st.update(audio_saved())        # réglage tout juste fait, pas encore relu
    level = st['level']
    return {'amp_on': st['amp_on'],
            'level': None if level is None else level - DB0,
            'vol_max': st['vol_max'] - DB0,
            'standby_min': int(st['standby_min']), 'wake': st['wake']}


def audio_action(req):
    new = {}
    for key, low, high, offset in (('vol_max', -40, -10, DB0),
                                   ('standby_min', 0, 240, 0)):
        if key in req:
            v = req[key]
            if type(v) is not int or not low <= v <= high:
                raise BadRequest(f'{key} hors limites')
            new[key] = v + offset
    if 'wake' in req:
        if type(req['wake']) is not bool:
            raise BadRequest('wake : booléen attendu')
        new['wake'] = req['wake']
    if not new:
        raise BadRequest('aucun réglage')
    with open(AUDIO_FILE + '.tmp', 'w') as f:
        json.dump({**audio_saved(), **new}, f)
        f.flush()
        os.fsync(f.fileno())        # sinon, vide après une coupure de courant
    os.replace(AUDIO_FILE + '.tmp', AUDIO_FILE)
    print('Audio :', new, flush=True)


def output_status():
    try:
        available = sorted(lsb_output.players())
    except (OSError, ValueError, KeyError):         # LMS muet
        available = []
    return {'player': lsb_output.active(), 'available': available}


def output_action(req):
    if SWITCH.to:
        raise BadRequest('Bascule en cours')
    try:
        lsb_output.move(str(req.get('player', '')))
    except ValueError as e:
        raise BadRequest(str(e))


# ---------- radios ----------

def radio_folder(create=False):
    """Index du dossier « Radios » au premier niveau des favoris (None si absent)."""
    top = lms('', 'favorites', 'items', 0, 500).get('loop_loop', [])
    for i, it in enumerate(top):
        if it.get('name') == RADIO_DIR and it.get('hasitems') and not it.get('isaudio'):
            return str(i)
    if not create:
        return None
    lms('', 'favorites', 'addlevel', f'title:{RADIO_DIR}', 'item_id:0')
    return '0'


def radio_items(folder):
    r = lms('', 'favorites', 'items', 0, 500, f'item_id:{folder}', 'want_url:1')
    return r.get('loop_loop', [])


def radio_mine():
    folder = radio_folder()
    if folder is None:
        return []
    return [{'name': it.get('name', ''), 'url': it.get('url', ''), 'logo': it.get('image', '')}
            for it in radio_items(folder) if it.get('isaudio') and it.get('url')]


def radio_status():
    return {'mine': radio_mine()}


def text(req, key, n):
    v = req.get(key, '')
    if not isinstance(v, str) or len(v) > n:
        raise BadRequest(f'{key} invalide')
    return v.strip()


def gone_radios():
    """Radios retirées : {adresse: {name, logo, index}}, la plus récente en dernier."""
    try:
        with open(RADIO_GONE) as f:
            gone = json.load(f)
        return gone if isinstance(gone, dict) else {}
    except (OSError, ValueError):
        return {}


def remember_radio(url, item, index):
    logo = item.get('image') or ''
    m = re.fullmatch(r'/?imageproxy/([^/]+)/image[^/]*', logo)      # adresse d'origine
    gone = gone_radios()
    gone.pop(url, None)
    gone[url] = {'name': item.get('name', ''), 'index': index,
                 'logo': urllib.parse.unquote(m[1]) if m else '' if generic(logo) else logo}
    with open(RADIO_GONE + '.tmp', 'w') as f:
        json.dump(dict(list(gone.items())[-20:]), f, ensure_ascii=False)
    os.replace(RADIO_GONE + '.tmp', RADIO_GONE)


def radio_action(req):
    act = req.get('action')
    url = text(req, 'url', 1000)
    if not url or '://' not in url:
        raise BadRequest('adresse invalide')
    with RADIO_LOCK:
        if act == 'add':
            name = text(req, 'name', 120) or url
            logo = text(req, 'logo', 1000)
            if lms('', 'favorites', 'exists', url).get('exists'):
                return
            folder = radio_folder(create=True)
            n = len(radio_items(folder))
            old = gone_radios().get(url)
            if old:                     # retirée plus tôt : comme avant
                name, n = old['name'] or name, min(old['index'], n)
            logo = logo or (old or {}).get('logo') or FOUND_LOGOS.get(url, '')
            cmd = ['favorites', 'add', f'item_id:{folder}.{n}', f'title:{name}', f'url:{url}']
            if logo.startswith(('http://', 'https://')) or (old and logo and logo == old['logo']):
                cmd.append(f'icon:{logo}')
            lms('', *cmd)
            print('Radio ajoutée :', name, flush=True)
        elif act == 'remove':
            folder = radio_folder()
            items = radio_items(folder) if folder is not None else []
            for i, it in enumerate(items):
                if it.get('url') == url:
                    remember_radio(url, it, i)
                    lms('', 'favorites', 'delete', f'item_id:{folder}.{i}')
                    print('Radio retirée :', it.get('name'), flush=True)
                    return
            lms('', 'favorites', 'delete', f'url:{url}')        # rangée hors du dossier
        else:
            raise BadRequest('action inconnue')


def radio_search(q):
    q = q.strip()[:60]
    if len(q) < 2:
        raise BadRequest('recherche trop courte')
    url = RB_SEARCH + '?' + urllib.parse.urlencode(
        {'name': q, 'order': 'votes', 'reverse': 'true', 'hidebroken': 'true', 'limit': '60'})
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=8) as r:
        stations = json.load(r)
    mine = {m['url'] for m in radio_mine()}
    out, seen = [], set()
    FOUND_LOGOS.clear()
    for st in stations:
        u = st.get('url_resolved') or st.get('url') or ''
        if not u or u in seen:
            continue
        seen.add(u)
        FOUND_LOGOS[u] = st.get('favicon') or ''
        codec, rate = (st.get('codec') or '').strip(), st.get('bitrate') or 0
        fmt = f'{codec} {rate} kb/s'.strip() if rate else codec
        info = ' · '.join(x for x in (fmt, st.get('countrycode') or '') if x)
        out.append({'name': (st.get('name') or '').strip()[:80], 'url': u,
                    'logo': st.get('favicon') or '', 'info': info,
                    'mine': u in mine or st.get('url') in mine})
        if len(out) == 25:
            break
    return {'results': out}


def fetch_image(src, timeout=8):
    """Image d'une adresse http(s) ou d'un chemin LMS ; ValueError ou OSError sinon."""
    from PIL import Image           # python3-pil, chargé à la première image
    if src.startswith(('http://', 'https://')):
        url = src
    elif src and '://' not in src:
        url = LMS_URL + '/' + src.lstrip('/')
    else:
        raise ValueError('adresse')
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(LOGO_MAX + 1)
    if len(data) > LOGO_MAX:
        raise ValueError('trop gros')
    img = Image.open(io.BytesIO(data))
    img.load()
    return img.convert('RGBA')


def to_jpeg(img, px, inner):
    """Image centrée dans px x px, proportions gardées, son grand côté à inner."""
    from PIL import Image
    k = inner / max(img.width, img.height)
    img = img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.LANCZOS)
    out = Image.new('RGB', (px, px), LOGO_BG)
    out.paste(img, ((px - img.width) // 2, (px - img.height) // 2), img)
    buf = io.BytesIO()
    out.save(buf, 'JPEG', quality=88)
    return buf.getvalue()


def radio_logo(src, px, fill=False):
    """Logo en JPEG px x px, proportions gardées, sur le fond de l'écran (fill : recadré
    en carré, sans marge) ; None si illisible."""
    px = max(32, min(640, px))
    os.makedirs(LOGO_CACHE, exist_ok=True)
    path = os.path.join(LOGO_CACHE, hashlib.sha1(f'{src}|{px}|{int(fill)}'.encode()).hexdigest())
    if os.path.exists(path + '.jpg'):
        with open(path + '.jpg', 'rb') as f:
            return f.read()
    try:
        if time.time() - os.path.getmtime(path + '.none') < LOGO_RETRY:
            return None                 # échec récent : pas de nouvel essai
    except OSError:
        pass
    if not src or ('://' in src and not src.startswith(('http://', 'https://'))):
        return None
    try:
        img = fetch_image(src)
        if fill:                                # pochette : carré central, toute la place
            side = min(img.width, img.height)
            x, y = (img.width - side) // 2, (img.height - side) // 2
            img = img.crop((x, y, x + side, y + side))
        inner = px if fill else round(px * 0.86)    # marge autour d'un logo
        if px > 256:                            # accueil : pas de favicon étalé et flou
            inner = min(inner, round(LOGO_ZOOM * max(img.width, img.height)))
        jpg = to_jpeg(img, px, inner)
        with open(path + '.jpg', 'wb') as f:
            f.write(jpg)
        return jpg
    except Exception as e:      # réseau, format (SVG...), image abîmée
        print('logo illisible :', src[:100], '-', e, flush=True)
        open(path + '.none', 'w').close()
        return None


def generic(image):
    """Image passe-partout de LMS (radio.png...) : ne montre ni le morceau ni la radio."""
    return not image or image.lstrip('/').startswith('html/')


def radio_current(player):
    """Flux en cours sur ce lecteur, et la radio de « Mes radios » qui lui correspond ;
    None, None si ce n'est pas un flux."""
    tr = (lms(player, 'status', '-', 1, 'tags:KNxu').get('playlist_loop') or [{}])[0]
    if not int(tr.get('remote') or 0):
        return None, None
    url, name = (str(tr.get(k) or '').strip() for k in ('url', 'remote_title'))
    mine = radio_mine()
    # l'adresse d'abord ; le nom ensuite, car une radio peut renvoyer vers une autre adresse
    return tr, next((m for m in mine if m['url'] == url), None) or \
        next((m for m in mine if name and m['name'].strip().lower() == name.lower()), None)


def radio_now(player):
    tr, radio = radio_current(player)
    if tr is None:
        return {'name': '', 'url': ''}
    name = radio['name'] if radio else str(tr.get('remote_title') or '')
    if not radio and name in (tr.get('title'), os.path.basename(str(tr.get('url') or ''))):
        name = ''                   # titre du morceau ou nom de fichier : pas une radio
    name = re.sub(r'\s*\([^()]*\)$', '', name.strip()) or name.strip()       # sans « (FLAC) »
    return {'name': name if len(name) <= 32 else name[:30].rstrip() + '...',
            'url': radio['url'] if radio else ''}


def radio_cover(player, px):
    """Radio en cours sur ce lecteur : pochette du morceau, sinon logo de « Mes radios » ;
    None si aucun des deux. La pochette n'est pas gardée ici : il en passe une par morceau."""
    px = max(32, min(640, px))
    tr, radio = radio_current(player)
    if tr is None:
        return None
    art = str(tr.get('artwork_url') or '')
    logo = radio['logo'] if radio and not generic(radio['logo']) else ''
    if not generic(art) and art.lstrip('/') != logo.lstrip('/'):
        try:
            return to_jpeg(fetch_image(art, 3), px, px)      # l'écran attend 5 s
        except Exception as e:      # réseau, format, image abîmée : le logo à la place
            print('pochette de radio illisible :', art[:100], '-', e, flush=True)
    return radio_logo(logo, px) if logo else None


# ---------- favoris (hors radios) ----------

def fav_status():
    top = lms('', 'favorites', 'items', 0, 500, 'want_url:1').get('loop_loop', [])
    return {'items': [{'name': it.get('name', ''), 'url': it['url'], 'image': it.get('image', ''),
                       'type': it.get('type', 'audio')}
                      for it in top if it.get('isaudio') and it.get('url')]}


def fav_action(req):
    act = req.get('action')
    url = text(req, 'url', 1000)
    if not url or ':' not in url:
        raise BadRequest('adresse invalide')
    with RADIO_LOCK:
        top = lms('', 'favorites', 'items', 0, 500, 'want_url:1').get('loop_loop', [])
        if act == 'add':
            if any(it.get('url') == url for it in top):
                return
            name = text(req, 'name', 200) or url
            image = text(req, 'image', 1000)
            cmd = ['favorites', 'add', f'item_id:{len(top)}', f'title:{name}', f'url:{url}']
            if image:
                cmd.append(f'icon:{image}')
            lms('', *cmd)
            print('Favori ajouté :', name, flush=True)
        elif act == 'remove':
            for i, it in enumerate(top):
                if it.get('url') == url and it.get('isaudio'):
                    lms('', 'favorites', 'delete', f'item_id:{i}')
                    print('Favori retiré :', it.get('name'), flush=True)
                    return
        else:
            raise BadRequest('action inconnue')


def env_file(path):
    return dict(ln.split('=', 1) for ln in read(path).splitlines()
                if '=' in ln and not ln.startswith('#'))


def settings_status():
    def number(conf, key, start):
        try:
            return int(conf.get(key, start))
        except ValueError:
            return start
    disp, ir = env_file('/etc/default/lsb-display'), env_file('/etc/default/lsb-ir')
    try:
        begin, end = (int(h) for h in disp.get('LSB_NIGHT', '23-7').split('-'))
    except ValueError:
        begin, end = 23, 7
    keys = {'key_' + k: lsb_settings.default_action(k) for k in lsb_settings.KEYS}
    return {'display': {'day': number(disp, 'LSB_BRIGHT_DAY', 8),
                        'night': number(disp, 'LSB_BRIGHT_NIGHT', 2),
                        'from': begin, 'to': end, **lsb_settings.load('display')},
            'remote': {'vol_step': number(ir, 'IR_VOL_STEP', 2), **keys,
                       **lsb_settings.load('remote')},
            'bluetooth': {'enabled': True, 'name': env_file('/etc/default/lsb-bt')
                          .get('BT_NAME', 'LOSSLESS BOX').strip('"\''),
                          **lsb_settings.load('bluetooth')},
            'actions': lsb_settings.ACTIONS}


def settings_action(req):
    if not req or not set(req) <= set(lsb_settings.CHECKS):
        raise BadRequest('réglage inconnu')
    try:
        for part, new in req.items():
            lsb_settings.save(part, new)
    except ValueError as e:
        raise BadRequest(str(e))
    print('Paramètres :', json.dumps(req, ensure_ascii=False), flush=True)


def config(req):
    """Demande à lsb-config, qui a les droits que ce service n'a pas."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(40)
            s.connect(CONFIG_SOCK)
            s.sendall(json.dumps(req).encode() + b'\n')
            r = json.loads(s.makefile('rb').readline())
    except (OSError, ValueError) as e:
        raise Unavailable(f'lsb-config : {e}')
    if 'error' in r:
        raise BadRequest(r['error'])
    return r


def config_post(req):
    if req.get('op') == 'rescan':
        print('LMS : analyse demandée', flush=True)
        lms('', 'rescan')
        return {}
    if req.get('op') in ('root', 'ssh', 'ssh_add'):
        try:                        # une session laissée ouverte ne suffit pas
            ADMIN.verify(req.pop('admin', '') if isinstance(req.get('admin'), str) else '')
        except lsb_admin.Refused as e:
            raise BadRequest('Mot de passe des Paramètres incorrect' if 'incorrect' in str(e) else str(e))
    return config(req)


def backup():
    audio = audio_saved()
    if 'vol_max' in audio:
        audio['vol_max'] -= DB0
    saved = {part: lsb_settings.load(part) for part in lsb_settings.CHECKS}
    return {'lsb': 1, 'settings': saved, 'audio': audio, 'name': config({'op': 'status'})['name']}


def restore(req):
    """Tout est vérifié avant d'écrire quoi que ce soit."""
    parts = req.get('settings')
    if req.get('lsb') != 1 or not isinstance(parts, dict) or not set(parts) <= set(lsb_settings.CHECKS):
        raise BadRequest('Ce fichier n\'est pas une sauvegarde de la box')
    for part, new in parts.items():
        checks = lsb_settings.CHECKS[part]
        if not isinstance(new, dict) or not all(k in checks and checks[k](v) for k, v in new.items()):
            raise BadRequest('Sauvegarde abîmée')
    if req.get('audio'):
        audio_action(req['audio'])
    for part, new in parts.items():
        lsb_settings.save(part, {**dict.fromkeys(lsb_settings.CHECKS[part]), **new})
    if req.get('name'):
        config({'op': 'name', 'name': req['name']})
    print('Paramètres : sauvegarde remise', flush=True)
    return {}


ADMIN = lsb_admin.Admin()

ROUTES = {'/output': (output_status, output_action),
          '/bt': (bt_status, bt_action), '/system': (sys_status, sys_action),
          '/audio': (audio_status, audio_action), '/radio': (radio_status, radio_action),
          '/fav': (fav_status, fav_action)}
NO_LOCK = {'/radio', '/fav'}        # pas de D-Bus : sans attendre les autres routes
API_PATHS = set(ROUTES) | {'/radio/search', '/radio/logo', '/radio/cover', '/radio/now',
                            '/bt/cover', '/pair', '/clients',
                            '/admin', '/settings', '/config', '/backup'}
CLIENTS = lsb_clients.Clients()


def clients_status():
    return {'clients': CLIENTS.listing(), 'request': CLIENTS.pending()}


def clients_action(req):
    act = req.get('action')
    if act in ('accept', 'refuse'):
        if not CLIENTS.answer(text(req, 'code', 6), act == 'accept'):
            raise BadRequest('demande expirée')
    elif act == 'revoke':
        if not CLIENTS.revoke(text(req, 'id', 16)):
            raise BadRequest('téléphone inconnu')
    else:
        raise BadRequest('action inconnue')


class Handler(BaseHTTPRequestHandler):
    timeout = 5             # une connexion muette ne bloque pas le service
    tls = False             # page web et téléphones (ports 443 et 80)

    def handle(self):
        if self.tls:        # poignée de main ici, pas dans la boucle d'accueil
            try:
                self.connection.do_handshake()
            except (ssl.SSLError, OSError):
                return
        super().handle()

    def send(self, code, body, ctype, cache='no-store'):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', cache)
        if self.tls:
            self.send_header('Content-Security-Policy', f'frame-ancestors {FRAME_ANCESTORS}')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
        self.end_headers()
        self.wfile.write(body)

    def reply(self, code, obj):
        self.send(code, json.dumps(obj, ensure_ascii=False).encode(), 'application/json; charset=utf-8')

    def role(self):
        """'screen' (clé de l'API) ; sur la page web seulement, 'phone' (jeton) ou 'admin'
        (page Paramètres, mot de passe de départ changé) ; sinon None."""
        given = self.headers.get('X-LSB-Key', '')
        if given and hmac.compare_digest(given.encode(), KEY.encode()):
            return 'screen'
        if self.tls and CLIENTS.check(self.headers.get('X-LSB-Token', '')):
            return 'phone'
        if self.tls and ADMIN.state(self.headers.get('X-LSB-Admin', '')) == 'ok':
            return 'admin'
        return None

    def body(self):
        try:
            n = int(self.headers.get('Content-Length', ''))
            if not 0 < n <= BODY_MAX:
                raise ValueError
            req = json.loads(self.rfile.read(n))
            if not isinstance(req, dict):
                raise ValueError
            return req
        except ValueError:
            raise BadRequest('requête illisible')

    def handle_api(self, act):
        url = urllib.parse.urlsplit(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        if not self.tls and not act and url.path in ('/', '/lsb-ca.crt'):
            return self.serve_setup(url.path)
        if self.tls and url.path.startswith('/lms/'):
            if self.role() is None:
                return self.reply(403, {'error': 'clé refusée'})
            return self.relay_lms(act, url)
        if self.tls and url.path not in API_PATHS:
            return self.serve_static(url.path) if not act else self.reply(404, {'error': 'inconnu'})
        if self.tls and url.path == '/pair':
            return self.handle_pair(act, query)
        if self.tls and act and url.path == '/admin':
            return self.handle_admin()
        role = self.role()
        if role is None:
            return self.reply(403, {'error': 'clé refusée'})
        if url.path == '/settings':
            if role != 'admin':
                return self.reply(403, {'error': 'réservé à la page Paramètres'})
            return self.handle_route(url.path, act, settings_status, settings_action)
        if url.path in ('/config', '/backup'):
            if role != 'admin':
                return self.reply(403, {'error': 'réservé à la page Paramètres'})
            return self.handle_config(url.path, act)
        if url.path == '/clients':
            if role == 'phone':
                return self.reply(403, {'error': 'réservé à l\'écran'})
            return self.handle_route(url.path, act, clients_status, clients_action)
        if not act and url.path in ('/radio/search', '/radio/logo', '/radio/cover', '/radio/now',
                                    '/bt/cover'):
            return self.handle_radio(url.path, query)
        if url.path not in ROUTES or url.query:
            return self.reply(404, {'error': 'inconnu'})
        status, action = ROUTES[url.path]
        if url.path == '/bt' and role == 'screen':
            CLIENTS.screen_seen()
        if url.path == '/bt' and role in ('screen', 'admin'):
            status = lambda: {**bt_status(), 'client': CLIENTS.pending()}     # noqa: E731
        if url.path in NO_LOCK:
            return self.handle_route(url.path, act, status, action)
        with API_LOCK:
            return self.handle_route(url.path, act, status, action)

    def handle_admin(self):
        """Connexion à la page Paramètres, et mot de passe."""
        token = self.headers.get('X-LSB-Admin', '')
        try:
            req = self.body()
            act = req.get('action')
            get = lambda k: req[k] if isinstance(req.get(k), str) else ''     # noqa: E731
            if act == 'login':
                return self.reply(200, ADMIN.login(get('user'), get('password')))
            if ADMIN.state(token) is None:
                return self.reply(403, {'error': 'session fermée'})
            if act == 'password':
                ADMIN.change(token, get('old'), get('new'))
            elif act == 'logout':
                ADMIN.logout(token)
            else:
                raise BadRequest('action inconnue')
            self.reply(200, {})
        except (BadRequest, lsb_admin.Refused) as e:
            self.reply(400, {'error': str(e)})
        except OSError as e:
            print('admin.json :', e, flush=True)
            self.reply(500, {'error': 'échec'})

    def handle_config(self, path, act):
        try:
            if path == '/config':
                r = config_post(self.body()) if act else config({'op': 'status'})
            else:
                r = restore(self.body()) if act else backup()
            self.reply(200, r)
        except BadRequest as e:
            self.reply(400, {'error': str(e)})
        except (OSError, ValueError, KeyError, Unavailable) as e:
            print('échec :', e, flush=True)
            self.reply(500, {'error': 'Service indisponible sur la box'})

    def handle_pair(self, act, query):
        try:
            if not act:
                return self.reply(200, CLIENTS.poll(query.get('id', '')))
            req = self.body()
            if 'id' in req:
                rid = text(req, 'id', 64)
                return self.reply(200, CLIENTS.cancel(rid) if req.get('cancel') is True
                                  else CLIENTS.submit(rid, text(req, 'code', 6)))
            r = CLIENTS.request(text(req, 'name', 100), req.get('facade') is True)
            if r is None:
                return self.reply(409, {'error': 'une demande est déjà en cours'})
            self.reply(200, r)
        except (BadRequest, lsb_clients.Refused) as e:
            self.reply(400, {'error': str(e)})
        except OSError as e:
            print('association :', e, flush=True)
            self.reply(500, {'error': 'échec'})

    def relay_lms(self, act, url):
        """Relais vers LMS (téléphones, en HTTPS) : JSON-RPC et images seulement."""
        path = url.path[len('/lms'):]
        if act and path == '/jsonrpc.js':
            try:
                data = json.dumps(self.body()).encode()
            except BadRequest as e:
                return self.reply(400, {'error': str(e)})
            req = urllib.request.Request(LMS_URL + path, data=data,
                                         headers={'Content-Type': 'application/json'})
        elif not act and path.startswith(LMS_GET) and '..' not in path:
            req = urllib.request.Request(LMS_URL + path + ('?' + url.query if url.query else ''))
        else:
            return self.reply(404, {'error': 'inconnu'})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                body = r.read(LMS_MAX + 1)
                ctype = r.headers.get('Content-Type', 'application/octet-stream')
        except urllib.error.HTTPError as e:
            return self.reply(e.code if e.code in (404, 500) else 502, {'error': 'LMS : %d' % e.code})
        except (OSError, ValueError) as e:
            print('LMS injoignable :', e, flush=True)
            return self.reply(502, {'error': 'LMS injoignable'})
        if len(body) > LMS_MAX:
            return self.reply(502, {'error': 'réponse trop grande'})
        # pochette : son adresse change avec elle (coverid) ; JSON : jamais gardé
        self.send(200, body, ctype, cache='private, max-age=86400' if not act else 'no-store')

    def serve_setup(self, path):
        """Port 9080 : préparation du téléphone, avant qu'il ait l'autorité."""
        try:
            if path == '/':
                with open(os.path.join(WEB_DIR, 'setup.html'), 'rb') as f:
                    return self.send(200, signed('setup.html', f.read()), MIME['.html'], cache='no-cache')
            with open(TLS_CA, 'rb') as f:
                return self.send(200, f.read(), 'application/x-x509-ca-cert')
        except OSError:
            return self.reply(404, {'error': 'pas encore prêt'})

    def serve_static(self, path):
        rel = urllib.parse.unquote(path).lstrip('/') or 'index.html'
        root = os.path.realpath(WEB_DIR)
        full = os.path.realpath(os.path.join(root, rel))
        if not full.startswith(root + os.sep) or not os.path.isfile(full):
            return self.reply(404, {'error': 'inconnu'})
        try:
            with open(full, 'rb') as f:
                body = f.read()
        except OSError:
            return self.reply(404, {'error': 'inconnu'})
        ext = os.path.splitext(full)[1]
        body = signed(full, body)
        # polices : ne changent jamais ; le reste : relu à chaque ouverture
        self.send(200, body, MIME.get(ext, 'application/octet-stream'),
                  cache='max-age=2592000' if ext == '.ttf' else 'no-cache')

    def handle_radio(self, path, query):
        try:
            if path == '/radio/search':
                return self.reply(200, radio_search(query.get('q', '')))
            if path == '/bt/cover':
                jpg = EXTERNAL.cover(int(query.get('px', '640')))
                return self.send(200, jpg, 'image/jpeg') if jpg else \
                    self.reply(404, {'error': 'pas de pochette'})
            if path in ('/radio/cover', '/radio/now'):
                player = query.get('player', '')
                if not re.fullmatch(r'[0-9a-f]{2}(:[0-9a-f]{2}){5}', player):
                    raise BadRequest('lecteur invalide')
                if path == '/radio/now':
                    return self.reply(200, radio_now(player))
                jpg = radio_cover(player, int(query.get('px', '640')))
                if jpg is None:
                    return self.reply(404, {'error': 'pas d\'image'})
                return self.send(200, jpg, 'image/jpeg')
            jpg = radio_logo(query.get('u', ''), int(query.get('px', '144')), query.get('fill') == '1')
            if jpg is None:
                return self.reply(404, {'error': 'pas de logo'})
            self.send(200, jpg, 'image/jpeg', cache='private, max-age=86400')   # gardé par le téléphone
        except BadRequest as e:
            self.reply(400, {'error': str(e)})
        except (OSError, ValueError) as e:
            print('radio, échec :', e, flush=True)
            self.reply(502, {'error': 'annuaire injoignable'})

    def handle_route(self, path, act, status, action):
        try:
            if act:
                action(self.body())
            self.reply(200, status())
        except BadRequest as e:
            self.reply(400, {'error': str(e)})
        except (dbus.DBusException, subprocess.SubprocessError, OSError,
                Unavailable) as e:
            print('échec :', e, flush=True)
            self.reply(500, {'error': 'échec'})

    def do_GET(self):
        self.handle_api(False)

    def do_POST(self):
        self.handle_api(True)

    def log_message(self, *a):
        pass                # l'écran interroge chaque seconde : journal muet


class TLSHandler(Handler):
    tls = True
    protocol_version = 'HTTP/1.1'       # connexion gardée : moins de poignées de main


def ap_ip():
    """Adresse de la box sur LSB-Setup, None s'il est fermé."""
    try:
        return json.loads(read(AP_FILE) or '{}').get('ip')
    except (OSError, ValueError):
        return None


class PortalHandler(Handler):
    """Port 80, en HTTP. Par le réseau de la maison : la page web, comme en HTTPS
    (choix et risque : docs/SECURITE.md). Par LSB-Setup : la page Paramètres
    seulement, ni musique, ni association, ni clé de l'écran."""
    tls = True              # mêmes accès que la page en HTTPS
    protocol_version = 'HTTP/1.1'
    PAGES = ('/parametres.', '/fonts/', '/icons/')
    handle = BaseHTTPRequestHandler.handle      # sans négociation TLS

    def setup_ip(self):
        """Adresse de LSB-Setup si la demande arrive par lui, sinon None."""
        ip = ap_ip()
        return ip if ip and self.connection.getsockname()[0] == ip else None

    def role(self):
        if not self.setup_ip():
            return super().role()
        return 'admin' if ADMIN.state(self.headers.get('X-LSB-Admin', '')) == 'ok' else None

    def handle_api(self, act):
        path = urllib.parse.urlsplit(self.path).path
        ip = self.setup_ip()
        if not ip:
            return super().handle_api(act)
        if not self.client_address[0].startswith(AP_NET):
            return self.reply(403, {'error': 'réservé au point d\'accès'})
        if path in API_PATHS - {'/pair'} or (not act and path.startswith(self.PAGES)):
            return super().handle_api(act)
        # tests de portail captif (Android, Apple, Windows) : le téléphone ouvre la page
        self.send_response(302)
        self.send_header('Location', f'http://{ip}/parametres.html')
        self.send_header('Content-Length', '0')
        self.send_header('Connection', 'close')
        self.end_headers()


def serve_portal():
    """Port 80 : réessaie s'il est occupé, le reste du service n'en dépend pas."""
    while True:
        try:
            srv = ThreadingHTTPServer(('', HTTP_PORT), PortalHandler)
            break
        except OSError as e:
            print(f'port {HTTP_PORT} :', e, flush=True)
            time.sleep(30)
    srv.serve_forever()


class TLSServer(ThreadingHTTPServer):
    daemon_threads = True
    ctx = None
    stamp = 0

    def load(self):
        """Certificat refait (nouvelle adresse) : pris sans redémarrer."""
        try:
            stamp = os.stat(TLS_CERT).st_mtime_ns
            if stamp != self.stamp:
                self.ctx.load_cert_chain(TLS_CERT, TLS_KEY)
                self.stamp = stamp
        except (OSError, ssl.SSLError) as e:      # en cours d'écriture : à la prochaine connexion
            print('certificat :', e, flush=True)

    def get_request(self):
        sock, addr = self.socket.accept()
        self.load()
        return self.ctx.wrap_socket(sock, server_side=True, do_handshake_on_connect=False), addr


def serve_tls():
    """Page web en HTTPS, si le certificat est en place (lsb-cert.sh)."""
    if not (os.path.isfile(TLS_CERT) and os.path.isfile(TLS_KEY)):
        # première installation : fait dès que la box a une adresse
        print('Pas encore de certificat (lsb-cert.sh) : HTTPS en attente', flush=True)
        while not (os.path.isfile(TLS_CERT) and os.path.isfile(TLS_KEY)):
            time.sleep(3)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(TLS_CERT, TLS_KEY)
    TLSServer.ctx = ctx
    srv = TLSServer(('', HTTPS_PORT), TLSHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f'HTTPS prêt sur le port {HTTPS_PORT}', flush=True)


if __name__ == '__main__':
    with open(KEY_FILE) as f:
        KEY = f.read().strip()
    if len(KEY) < 32:
        sys.exit(f'{KEY_FILE} : clé absente ou trop courte')
    threading.Thread(target=serve_tls, daemon=True).start()
    threading.Thread(target=serve_portal, daemon=True).start()
    print(f'Prêt sur le port {PORT}', flush=True)
    ThreadingHTTPServer.daemon_threads = True
    ThreadingHTTPServer(('', PORT), Handler).serve_forever()
