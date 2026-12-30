#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — réglages système de la page Paramètres (réseau, nom,
NAS, système).

lsb-api est enfermé (aucun accès à /etc) : il transmet les demandes ici, par
/run/lsb-config/sock (root seul), une ligne JSON par demande :
  {"op": "status"}                            état du réseau, du nom et du NAS
  {"op": "scan"}                              réseaux Wi-Fi visibles
  {"op": "wifi", ssid, psk, hidden}           rejoindre un réseau (psk vide : clé connue)
  {"op": "forget", ssid}                      oublier un réseau (pas celui en service)
  {"op": "radio", on}                         activer / couper le Wi-Fi
  {"op": "band", band}                        "" (automatique), "a" (5 GHz) ou "bg" (2,4 GHz) seulement,
                                              pour le réseau en service ; gardé dans son profil
  {"op": "ip", dev, method, address, prefix, gateway, dns}
  {"op": "keep"} | {"op": "undo"}             garder / annuler le changement de réseau
  {"op": "name", name}                        nom de la box
  {"op": "nas", share, user, password}        partage de musique, essayé avant d'être gardé
  {"op": "system"}                            état du système : heure, SSH, mises à jour, pannes
  {"op": "root", password}                    mot de passe root (lsb-api a vérifié celui de la page)
  {"op": "ssh", mode}                         "all" (mot de passe ou clé), "keys" (clé) ou "off"
  {"op": "ssh_add", key} | {"op": "ssh_del", id}   clés autorisées
  {"op": "timezone", zone}
  {"op": "update", what}                      "check", "install" ou "lms" : voir lsb-maj.py
  {"op": "journal"}                           journal de la box, mots de passe et clés masqués

Un changement de réseau est essayé en mémoire, et écrit seulement une fois confirmé :
une coupure de courant ramène donc l'ancien. Il est annulé s'il n'est pas confirmé dans les CONFIRM_SECS : NetworkManager le fait lui-même (« checkpoint »), même si ce
service s'arrête. Le Wi-Fi coupé, que les checkpoints ne couvrent pas, est
remis par un minuteur d'ici, ou au démarrage de ce service (RADIO_FILE).
"""
import ipaddress
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time

import dbus

RUN = '/run/lsb-config'
SOCK = RUN + '/sock'
PENDING = RUN + '/pending'                      # vu par lsb-netsetup : ne pas toucher au Wi-Fi
AP_FILE = '/run/lsb/ap.json'                    # écrit par lsb-netsetup : point d'accès ouvert
SCAN_FILE = '/run/lsb/wifi-scan.json'
RADIO_FILE = '/var/lib/lsb-config/radio-coupee'  # coupure du Wi-Fi pas encore confirmée
CONFIRM_SECS = 120
WORK_SECS = 90                                  # durée maxi de l'essai lui-même
SUFFIX_5G = ' (5 GHz)'                          # profil jumeau de lsb-netsetup
BANDS = {'a': '5 GHz', 'bg': '2,4 GHz'}
AP_CON, AP_SSID = 'lsb-setup', 'LSB-Setup'
AP_NET = ipaddress.ip_network('10.42.0.0/24')
CERT = '/usr/local/lib/lsb/lsb-cert.sh'
NAS_CONF, NAS_DIR = '/etc/default/lsb-nas', '/media/nas/musique'
NAS_CRED = '/etc/lsb/smb-musique.cred'
NAS_UNIT = 'media-nas-musique'
NAS_OPTS = 'iocharset=utf8,uid=0,gid=0,file_mode=0444,dir_mode=0555,noperm,soft'
FSTAB, PREFS = '/etc/fstab', '/var/lib/squeezeboxserver/prefs/server.prefs'
NM = 'org.freedesktop.NetworkManager'
SSH_CONF = '/etc/ssh/sshd_config.d/00-lsb.conf'  # lu avant le reste : il l'emporte
SSH_KEYS = '/root/.ssh/authorized_keys'
MAJ, MAJ_FILE, MAJ_UNIT = '/usr/local/lib/lsb/lsb-maj.py', '/run/lsb/maj.json', 'lsb-maj'
ZONES = '/usr/share/zoneinfo'
JOURNAL_LINES = 4000


class Refused(Exception):
    """Refus, avec la raison à afficher."""


def log(*a):
    print(*a, flush=True)


def run(*cmd, timeout=30, **kw):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 1, '', 'timeout')


def nm(*args, timeout=30):
    return run('nmcli', *args, timeout=timeout)


def fields(line):
    """Ligne de nmcli -t : séparateur « : », échappé par une barre inverse."""
    return [re.sub(r'\\(.)', r'\1', f) for f in re.findall(r'((?:\\.|[^:\\])*)(?::|$)', line)]


def write(path, text, mode=0o644):
    fd = os.open(path + '.lsb', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())        # sinon, vide après une coupure de courant
    os.chmod(path + '.lsb', mode)
    os.replace(path + '.lsb', path)
    d = os.open(os.path.dirname(path), os.O_RDONLY)
    os.fsync(d)                     # le nom aussi
    os.close(d)


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ''


def text(req, key, limit, empty=True):
    v = req.get(key, '')
    if not isinstance(v, str) or len(v) > limit or not v.isprintable() or not (v or empty):
        raise Refused(f'{key} : valeur refusée')
    return v


# ---------- réseau : lecture ----------

def devices():
    """{interface: (état, UUID du profil actif)} pour le câble et le Wi-Fi."""
    out = {}
    for line in nm('-t', '-f', 'DEVICE,STATE,CON-UUID', 'dev').stdout.splitlines():
        dev, state, uuid = (fields(line) + ['', ''])[:3]
        if dev in ('eth0', 'wlan0'):
            out[dev] = (state, uuid)
    return out


def profiles():
    """Profils Wi-Fi : [(UUID, nom, SSID)]."""
    out = []
    for line in nm('-t', '-f', 'UUID,TYPE,NAME', 'con', 'show').stdout.splitlines():
        uuid, typ, name = (fields(line) + ['', ''])[:3]
        if typ == '802-11-wireless' and name != AP_CON:
            ssid = nm('-e', 'no', '-g', '802-11-wireless.ssid', 'con', 'show', uuid).stdout.rstrip('\n')
            out.append((uuid, name, ssid))
    return out


def band_of(uuid, name):
    """Bande imposée au réseau : "" (automatique), "a" ou "bg"."""
    if not uuid or name.endswith(SUFFIX_5G):    # profil jumeau : signe du mode automatique
        return ''
    b = nm('-g', '802-11-wireless.band', 'con', 'show', uuid).stdout.strip()
    return b if b in BANDS else ''


def mhz():
    """Fréquence de la liaison Wi-Fi, 0 si aucune."""
    m = re.search(r'freq: (\d+)', run('iw', 'dev', 'wlan0', 'link').stdout)
    return int(m[1]) if m else 0


def radio():
    return nm('radio', 'wifi').stdout.strip() == 'enabled'


def ip_state(dev, state, uuid):
    d = {'connected': state == 'connected', 'method': 'auto', 'address': '', 'prefix': 24,
         'gateway': '', 'dns': ''}
    if not d['connected']:
        return d
    g = lambda f: nm('-e', 'no', '-g', f, 'dev', 'show', dev).stdout.strip().split('\n')[0].split(' | ')[0]   # noqa: E731
    addr, _, prefix = g('IP4.ADDRESS').partition('/')
    d.update(address=addr, prefix=int(prefix or 24), gateway=g('IP4.GATEWAY'), dns=g('IP4.DNS'),
             method=nm('-g', 'ipv4.method', 'con', 'show', uuid).stdout.strip())
    return d


def address(dev, secs=0):
    """Adresse IPv4 de l'interface, attendue au plus secs secondes."""
    end = time.monotonic() + secs
    while True:
        a = nm('-g', 'IP4.ADDRESS', 'dev', 'show', dev).stdout.strip().partition('/')[0]
        if a or time.monotonic() >= end:
            return a
        time.sleep(0.5)


def status():
    devs = devices()
    known = profiles()
    st = {dev: ip_state(dev, *devs.get(dev, ('', ''))) for dev in ('eth0', 'wlan0')}
    cur = devs.get('wlan0', ('', ''))[1]
    st['wlan0'].update(enabled=radio(), ssid=next((s for u, _, s in known if u == cur), ''),
                       known=sorted({s for _, _, s in known}), mhz=mhz(),
                       band=band_of(cur, next((n for u, n, _ in known if u == cur), '')))
    st['name'] = socket.gethostname()
    st['nas'] = nas_state()
    st['job'] = JOB.state()
    return st


def scan(_req=None):
    if not radio():
        raise Refused('Le Wi-Fi est coupé')
    best = {}
    for line in nm('-t', '-f', 'SSID,SIGNAL,SECURITY', 'dev', 'wifi', 'list', 'ifname', 'wlan0',
                   '--rescan', 'yes').stdout.splitlines():
        ssid, sig, sec = (fields(line) + ['', ''])[:3]
        if ssid and ssid != AP_SSID and int(sig or 0) > best.get(ssid, {'signal': -1})['signal']:
            best[ssid] = {'ssid': ssid, 'signal': int(sig or 0), 'secure': sec not in ('', '--')}
    # point d'accès ouvert : la radio peut ne plus rien voir, prendre la liste d'avant
    if os.path.exists(AP_FILE) and len(best) < 2:
        try:
            best.update({n['ssid']: n for n in json.loads(read(SCAN_FILE)) if n['ssid'] not in best})
        except (ValueError, TypeError, KeyError):
            pass
    return {'networks': sorted(best.values(), key=lambda n: -n['signal'])}


# ---------- travail en cours et confirmation ----------

def manager():
    return dbus.Interface(dbus.SystemBus().get_object(NM, '/org/freedesktop/NetworkManager'), NM)


class Job:
    """Un changement à la fois. Le réseau peut couper la page : la demande est
    acceptée tout de suite, et la page suit l'avancement dans « status »."""

    def __init__(self):
        self.lock = threading.Lock()
        self.running = ''
        self.result = None                  # {"ok", "msg", "n"} du dernier changement
        self.count = 0
        self.pending = None                 # {"until", "undo", "keep", "msg"} à confirmer

    def state(self):
        with self.lock:
            p = self.pending
            return {'running': self.running, 'result': self.result,
                    'confirm': p and {'left': max(0, round(p['until'] - time.monotonic())),
                                      'msg': p['msg']}}

    def finish(self, ok, msg):
        with self.lock:
            self.count += 1
            self.running = ''
            self.result = {'ok': ok, 'msg': msg, 'n': self.count}
        log(('OK : ' if ok else 'Échec : ') + msg)

    def start(self, what, work, *args):
        if updating():
            raise Refused('Une mise à jour est en cours : attends la fin')
        with self.lock:
            if self.running or self.pending:
                raise Refused('Un changement est déjà en cours')
            self.running = what
        threading.Thread(target=self.run, args=(work, args), daemon=True).start()

    def run(self, work, args):
        try:
            msg = work(*args)
            if msg:                         # None : la confirmation est attendue
                self.finish(True, msg)
        except Refused as e:
            self.finish(False, str(e))
        except Exception as e:
            log('erreur :', repr(e))
            self.finish(False, 'Le changement a échoué')

    def ask(self, msg, undo, keep):
        """Changement fait : gardé si on le confirme, sinon annulé."""
        p = {'until': time.monotonic() + CONFIRM_SECS, 'msg': msg, 'undo': undo, 'keep': keep}
        with self.lock:
            self.running, self.pending = '', p
        log('À confirmer :', msg)
        t = threading.Timer(CONFIRM_SECS, self.close, args=(False, p))
        t.daemon = True
        t.start()

    def close(self, keep, only=None):
        with self.lock:
            p = self.pending
            if not p or (only and p is not only):
                if only:
                    return
                raise Refused('Rien à confirmer')
            self.pending, self.running = None, 'fin'
        try:
            msg = (p['keep'] if keep else p['undo'])()
            self.finish(True, msg or ('Réglage gardé' if keep else 'Réglage annulé, réseau remis comme avant'))
        except Exception as e:
            log('erreur :', repr(e))
            self.finish(False, 'Réglage non gardé')
        finally:
            unlink(PENDING)


JOB = Job()


def unlink(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


class Checkpoint:
    """Photo du réseau par NetworkManager, remise toute seule après un délai."""

    def __init__(self, dev):
        self.dev, self.online = dev, bool(address(dev))
        path = manager().GetDeviceByIpIface(dev)
        # 2 : les profils créés depuis sont effacés au retour
        self.path = manager().CheckpointCreate([path], dbus.UInt32(WORK_SECS), dbus.UInt32(2))
        open(PENDING, 'w').close()

    def back(self):
        try:
            manager().CheckpointRollback(self.path, timeout=60)
        except dbus.DBusException as e:     # déjà remis par NetworkManager
            log('checkpoint :', e.get_dbus_message())
        end = time.monotonic() + 40
        while self.online:                  # la liaison retombe d'abord, puis revient
            time.sleep(2)
            if devices().get(self.dev, ('',))[0] == 'connected' and address(self.dev):
                break
            if time.monotonic() > end:
                return 'Réglage annulé, mais la liaison n\'est pas encore revenue'

    def drop(self):
        manager().CheckpointDestroy(self.path)

    def extend(self):
        # un peu plus que nous : c'est le filet, si ce service s'arrête
        manager().CheckpointAdjustRollbackTimeout(self.path, dbus.UInt32(CONFIRM_SECS + 10))


def with_checkpoint(dev, change, msg, keep):
    cp = Checkpoint(dev)
    try:
        change()
        cp.extend()
    except BaseException:
        cp.back()
        unlink(PENDING)
        raise
    cert(only_same_net=True)

    def kept():
        cp.drop()
        keep()
        cert()
    if dev == 'wlan0' and os.path.exists(AP_FILE):
        # première installation : le téléphone va perdre le point d'accès, il ne
        # pourra rien confirmer ; la connexion a réussi, on la garde
        try:
            kept()
        finally:
            unlink(PENDING)
        return f'{msg}. Adresse : {address(dev)}'
    JOB.ask(msg, cp.back, kept)


def cert(only_same_net=False):
    """Certificat HTTPS pour la nouvelle adresse (lsb-api le relit tout seul).

    Hors du réseau d'avant, le certificat change d'autorité, à réinstaller sur
    les téléphones : seulement une fois le changement confirmé."""
    if only_same_net:
        net = read('/etc/lsb/tls/ca.net').strip().rpartition('.')[0] + '.'
        ips = [nm('-g', 'IP4.ADDRESS', 'dev', 'show', d).stdout for d in ('eth0', 'wlan0')]
        if not any(i.startswith(net) for i in ips):
            return
    r = run(CERT)
    if r.stdout.strip() or r.returncode:
        log(r.stdout.strip() or r.stderr.strip())


# ---------- réseau : changements ----------

def wifi(req):
    ssid, psk = text(req, 'ssid', 32, empty=False), text(req, 'psk', 64)
    hidden = req.get('hidden') is True
    if ssid == AP_SSID or len(ssid.encode()) > 32:
        raise Refused('Nom de réseau refusé')
    if psk and len(psk) < 8:
        raise Refused('Une clé Wi-Fi a 8 caractères au moins')
    if not radio():
        raise Refused('Le Wi-Fi est coupé')
    JOB.start('wifi', join, ssid, psk, hidden)


def join(ssid, psk, hidden):
    old = [(u, n) for u, n, s in profiles() if s == ssid]

    def change():
        nonlocal uuid
        if old and not psk:                 # réseau connu : son profil 5 GHz d'abord
            tries = sorted(old, key=lambda p: not p[1].endswith(SUFFIX_5G))
        else:
            args = ['con', 'add', 'save', 'no', 'type', 'wifi', 'ifname', 'wlan0', 'con-name', f'wifi-{ssid}', 'ssid', ssid,
                    'connection.autoconnect-priority', '10', 'ipv6.method', 'disabled']
            if psk:
                args += ['wifi-sec.key-mgmt', 'wpa-psk', 'wifi-sec.psk', psk]
            if hidden:
                args += ['802-11-wireless.hidden', 'yes']
            m = re.search(r'\(([0-9a-f-]{36})\)', nm(*args).stdout)
            if not m:
                raise Refused('Réglages Wi-Fi refusés')
            tries = [(m[1], '')]
        for uuid, _ in tries:
            r = nm('-w', '35', 'con', 'up', uuid, timeout=40)
            if r.returncode == 0 and address('wlan0', 8):
                return
        err = (r.stderr + r.stdout).lower()
        if 'secrets' in err or 'password' in err or '802.1x' in err or 'supplicant' in err:
            raise Refused('Clé Wi-Fi incorrecte')
        if 'not found' in err or 'no network' in err or 'could not be found' in err:
            raise Refused('Réseau introuvable')
        raise Refused('Connexion impossible')

    def keep():
        for u, name, s in profiles():
            if s == ssid and psk and u != uuid:
                nm('con', 'delete', u)      # ancienne clé
            else:                           # le réseau choisi passe devant les autres
                prio = (10 if s == ssid else 0) + (10 if name.endswith(SUFFIX_5G) and s == ssid else 0)
                nm('con', 'mod', u, 'connection.autoconnect-priority', str(prio))

    uuid = ''
    return with_checkpoint('wlan0', change, f'Connectée à « {ssid} »', keep)


def band(req):
    want = req.get('band')
    if want not in ('', *BANDS):
        raise Refused('bande inconnue')
    if os.path.exists(AP_FILE):
        raise Refused('Choisis d\'abord ton réseau Wi-Fi')
    state, cur = devices().get('wlan0', ('', ''))
    known = profiles()
    ssid, name = next(((s, n) for u, n, s in known if u == cur), ('', ''))
    if state != 'connected' or not ssid:
        raise Refused('Le Wi-Fi n\'est pas connecté')
    if want == band_of(cur, name):
        return
    if want:
        JOB.start('band', set_band, want, cur, name, ssid)
        return
    # automatique : la liaison ne change pas, lsb-netsetup refait le profil 5 GHz
    if JOB.state()['running'] or JOB.state()['confirm']:
        raise Refused('Un changement est déjà en cours')
    if nm('con', 'mod', cur, '802-11-wireless.band', '').returncode:
        raise Refused('Réglage refusé')
    log('Bande Wi-Fi : automatique')


def set_band(want, cur, name, ssid):
    """Essaie une copie du profil limitée à la bande ; gardée, elle remplace les autres."""
    new = ''

    def change():
        nonlocal new
        before = {u for u, _, _ in profiles()}
        nm('con', 'clone', '--temporary', cur, name.removesuffix(SUFFIX_5G))
        new = next((u for u, _, s in profiles() if u not in before and s == ssid), '')
        if not new or nm('con', 'mod', '--temporary', new, '802-11-wireless.band', want,
                         'connection.autoconnect-priority', '10',
                         'connection.autoconnect-retries', '-1').returncode:
            raise Refused('Réglage refusé')
        for wait in (0, 4):                 # le pilote refuse parfois le premier essai
            time.sleep(wait)
            if nm('-w', '30', 'con', 'up', new, timeout=35).returncode == 0 and address('wlan0', 8):
                return
        raise Refused(f'« {ssid} » n\'est pas joignable en {BANDS[want]} : réseau remis comme avant')

    def keep():
        if nm('con', 'mod', new, '802-11-wireless.band', want).returncode:     # écrit sur le disque
            raise RuntimeError('profil non enregistré')
        for u, _, s in profiles():
            if s == ssid and u != new:
                nm('con', 'delete', u)

    return with_checkpoint('wlan0', change, f'Wi-Fi en {BANDS[want]}', keep)


def forget(req):
    ssid = text(req, 'ssid', 32, empty=False)
    known = profiles()
    cur = devices().get('wlan0', ('', ''))[1]
    if any(u == cur and s == ssid for u, _, s in known):
        raise Refused('Ce réseau est en service')
    if JOB.state()['confirm']:
        raise Refused('Un changement est déjà en cours')
    for u, _, s in known:
        if s == ssid:
            nm('con', 'delete', u)


def set_radio(req):
    if type(req.get('on')) is not bool:
        raise Refused('on : booléen attendu')
    if not req['on'] and os.path.exists(AP_FILE):
        raise Refused('Tu es connecté par LSB-Setup : il a besoin du Wi-Fi')
    if not req['on'] and devices().get('eth0', ('',))[0] != 'connected':
        raise Refused('Branche d\'abord le câble réseau : sans lui, la box serait injoignable')
    if req['on'] != radio():
        JOB.start('radio', radio_change, req['on'])


def radio_change(on):
    if on:
        nm('radio', 'wifi', 'on')
        return 'Wi-Fi activé'

    def undo():
        nm('radio', 'wifi', 'on')
        unlink(RADIO_FILE)
    write(RADIO_FILE, '')           # avant la coupure : remise au démarrage, même après une panne
    open(PENDING, 'w').close()
    r = nm('radio', 'wifi', 'off')
    if r.returncode:
        undo()
        unlink(PENDING)
        raise Refused('Le Wi-Fi ne se coupe pas')
    JOB.ask('Wi-Fi coupé', undo, lambda: unlink(RADIO_FILE))


def ip(req):
    dev = req.get('dev')
    state, uuid = devices().get(dev, ('', '')) if dev in ('eth0', 'wlan0') else ('', '')
    if state != 'connected' or not uuid:
        raise Refused('Cette liaison n\'est pas connectée')
    if req.get('method') == 'auto':
        conf = ['ipv4.method', 'auto', 'ipv4.gateway', '', 'ipv4.addresses', '', 'ipv4.dns', '']
        return JOB.start('ip', ip_change, dev, uuid, conf, None)
    try:
        prefix = req.get('prefix', 24)
        if type(prefix) is not int or not 8 <= prefix <= 30:
            raise ValueError
        a = ipaddress.IPv4Interface(f"{text(req, 'address', 15)}/{prefix}")
        gw = ipaddress.IPv4Address(text(req, 'gateway', 15))
        dns = ipaddress.IPv4Address(text(req, 'dns', 15) or str(gw))
    except ValueError:
        raise Refused('Adresse mal écrite')
    net = a.network
    if a.ip in (net.network_address, net.broadcast_address) or not a.ip.is_private or a.ip.is_loopback \
            or a.ip.is_link_local or net.overlaps(AP_NET):
        raise Refused('Cette adresse ne convient pas')
    if gw not in net or gw == a.ip:
        raise Refused('La passerelle n\'est pas dans le même réseau')
    other = 'wlan0' if dev == 'eth0' else 'eth0'
    if nm('-g', 'IP4.ADDRESS', 'dev', 'show', other).stdout.startswith(f'{a.ip}/'):
        raise Refused('Adresse déjà prise par l\'autre liaison de la box')
    conf = ['ipv4.method', 'manual', 'ipv4.addresses', str(a), 'ipv4.gateway', str(gw),
            'ipv4.dns', str(dns), 'ipv4.dad-timeout', '3000']       # refus si un autre appareil l'a
    JOB.start('ip', ip_change, dev, uuid, conf, str(a.ip))


def ip_change(dev, uuid, conf, addr):
    def change():
        if nm('con', 'mod', '--temporary', uuid, *conf).returncode:
            raise Refused('Réglage refusé')
        if nm('-w', '35', 'con', 'up', uuid, timeout=40).returncode:
            raise Refused('Adresse déjà prise sur le réseau, ou réseau injoignable' if addr
                          else 'Pas d\'adresse donnée par le réseau')
        # NetworkManager se contente de l'IPv6 : l'adresse demandée est-elle là ?
        now = address(dev, 8)
        if not now or (addr and now != addr):
            raise Refused('Adresse déjà prise par un autre appareil' if addr else 'Pas d\'adresse donnée par le réseau')

    def keep():
        known = profiles()                  # profil jumeau 5 GHz / 2,4 GHz : même adresse
        ssid = next((s for u, _, s in known if u == uuid), None)
        for u in {uuid, *(u for u, _, s in known if s == ssid)}:
            if nm('con', 'mod', u, *conf).returncode:       # sans --temporary : écrit
                raise OSError('profil non enregistré')

    return with_checkpoint(dev, change, f"Adresse {addr or 'automatique'}", keep)


# ---------- nom de la box ----------

def name(req):
    new = text(req, 'name', 32, empty=False).lower()
    if not re.fullmatch(r'[a-z0-9]([a-z0-9-]*[a-z0-9])?', new) or new == 'localhost':
        raise Refused('Lettres sans accent, chiffres et tirets seulement')
    old = socket.gethostname()
    if new == old:
        return
    r = run('hostnamectl', 'set-hostname', new)
    if r.returncode:
        log(r.stderr.strip())
        raise Refused('Nom refusé')
    hosts = [ln if ln.lstrip().startswith('#') else re.sub(rf'(?<=\s){re.escape(old)}(?=\s|$)', new, ln)
             for ln in read('/etc/hosts').splitlines()]
    write('/etc/hosts', '\n'.join(hosts) + '\n')
    log(f'Nom : {old} -> {new}')


# ---------- NAS ----------

def nas_conf():
    conf = {}
    for ln in read(NAS_CONF).splitlines():
        k, sep, v = ln.partition('=')
        if sep and not ln.startswith('#'):
            conf[k.strip()] = ''.join(shlex.split(v))
    return conf


def nas_cred():
    return dict(ln.split('=', 1) for ln in read(NAS_CRED).splitlines() if '=' in ln)


def nas_state():
    # sans toucher au dossier : l'ouvrir attendrait un NAS éteint
    mounted = any(ln.split()[1:3] == [NAS_DIR, 'cifs'] for ln in read('/proc/mounts').splitlines())
    cred = nas_cred()
    return {'share': nas_conf().get('NAS_SHARE', ''), 'user': cred.get('username', ''),
            'password': bool(cred.get('password')), 'mounted': mounted}


def nas(req):
    share = text(req, 'share', 200, empty=False).strip().replace('\\', '/').rstrip('/')
    m = re.fullmatch(r'//([A-Za-z0-9.-]+)/([\w $&()+./-]+)', share)
    if not m or '..' in m[2]:
        raise Refused('Écris le partage comme //192.168.1.20/musique')
    user, password = text(req, 'user', 64), text(req, 'password', 128)
    if not password and user == nas_cred().get('username'):
        password = nas_cred().get('password', '')       # vide : celui d'avant
    JOB.start('nas', nas_change, share, m[1], user, password)


def nas_try(share, vers, cred):
    """Montage d'essai, à l'écart ; numéro d'erreur, 0 si tout va bien."""
    d = RUN + '/essai'
    os.makedirs(d, exist_ok=True)
    r = run('mount', '-t', 'cifs', '-o', f'ro,vers={vers},credentials={cred},{NAS_OPTS}', share, d, timeout=20)
    if r.returncode == 0:
        try:
            os.listdir(d)
            return 0
        except OSError as e:
            return e.errno
        finally:
            run('umount', '-l', d)
    m = re.search(r'error\((\d+)\)', r.stderr)
    return int(m[1]) if m else -1


def nas_change(share, host, user, password):
    try:
        socket.create_connection((host, 445), timeout=4).close()
    except OSError:
        raise Refused(f'Le NAS {host} ne répond pas')
    tmp, conf = RUN + '/cred', nas_conf()
    cred = f'username={user}\npassword={password}\n' if user else 'username=guest\npassword=\n'
    write(tmp, cred, 0o600)
    try:
        now = conf.get('NAS_VERS', '3.0')
        errors = []
        for vers in [now] + [v for v in ('3.1.1', '3.0', '2.1', '2.0') if v != now]:
            errors.append(nas_try(share, vers, tmp))
            if errors[-1] in (0, 13):
                break
        if errors[-1]:
            raise Refused('Identifiant ou mot de passe refusé par le NAS' if 13 in errors else
                          'Ce partage n\'existe pas sur le NAS' if 2 in errors or 6 in errors else
                          'Le NAS refuse la connexion')
    finally:
        unlink(tmp)
    saved = {p: read(p) for p in (NAS_CONF, NAS_CRED, FSTAB)}
    nas_unmount()
    try:
        nas_write(share, vers, cred)
        nas_mount()
    except Exception:
        for p, txt in saved.items():
            if txt or p != NAS_CRED:
                write(p, txt, 0o600 if p == NAS_CRED else 0o644)
        if saved[NAS_CRED]:
            nas_mount()
        raise
    media_dir()
    return 'NAS connecté. Lance une analyse si la musique a changé.'


def nas_write(share, vers, cred):
    txt = read(NAS_CONF)
    for k, v in (('NAS_SHARE', shlex.quote(share)), ('NAS_VERS', vers), ('NAS_CRED', NAS_CRED)):
        line = f'{k}={v}'
        txt, n = re.subn(rf'(?m)^{k}=.*$', lambda _: line, txt)
        if not n:
            txt = (txt.rstrip('\n') + '\n' if txt else '') + line + '\n'
    write(NAS_CONF, txt)
    write(NAS_CRED, cred, 0o600)
    # même ligne que install.sh
    fstab = [ln for ln in read(FSTAB).splitlines() if not ln.endswith('# lsb-nas')]
    fstab.append(f"{share.replace(' ', chr(92) + '040')} {NAS_DIR} cifs ro,vers={vers},credentials={NAS_CRED},{NAS_OPTS},"
                 '_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=20,'
                 'x-systemd.before=lyrionmusicserver.service 0 0 # lsb-nas')
    write(FSTAB, '\n'.join(fstab) + '\n')


def nas_unmount():
    run('systemctl', 'stop', NAS_UNIT + '.automount', NAS_UNIT + '.mount')
    if nas_state()['mounted']:              # un morceau ouvert dessus
        run('umount', '-l', NAS_DIR)


def nas_mount():
    os.makedirs(NAS_DIR, exist_ok=True)
    run('systemctl', 'daemon-reload')
    r = run('systemctl', 'restart', NAS_UNIT + '.automount')
    if r.returncode or run('ls', NAS_DIR, timeout=25).returncode or not nas_state()['mounted']:
        log(r.stderr.strip())
        raise Refused('Le partage ne se monte pas')


def media_dir():
    """Premier NAS de la box : l'ajouter aux dossiers de musique de LMS."""
    prefs = read(PREFS)
    m = re.search(r'(?m)^mediadirs:.*\n((?:- .*\n)*)', prefs)
    if not m or f'- {NAS_DIR}\n' in m[1]:
        return
    run('systemctl', 'stop', 'lyrionmusicserver', timeout=60)       # il réécrit ses réglages en s'arrêtant
    st = os.stat(PREFS)
    prefs = re.sub(r'(?m)^mediadirs:.*\n((?:- .*\n)*)', lambda m: f'mediadirs:\n{m[1]}- {NAS_DIR}\n', read(PREFS))
    write(PREFS, prefs, st.st_mode & 0o777)
    os.chown(PREFS, st.st_uid, st.st_gid)
    run('systemctl', 'start', 'lyrionmusicserver', timeout=60)


# ---------- Système ----------

def system(_req=None):
    # leap de chrony : « Normal » une fois calé sur un serveur
    ntp = run('chronyc', '-c', 'tracking', timeout=5).stdout.strip().split(',')
    failed = [ln.split()[0] for ln in run('systemctl', '--failed', '--plain', '--no-legend').stdout.splitlines() if ln.split()]
    try:
        maj = json.loads(read(MAJ_FILE) or '{}')
    except ValueError:
        maj = {}
    maj['running'] = updating()
    if maj.get('ok') is None and maj.get('what') and not maj['running']:
        maj.update(ok=False, msg='Mise à jour interrompue : relance-la')
    return {'timezone': os.path.realpath('/etc/localtime').removeprefix(ZONES + '/'), 'now': int(time.time()),
            'offset': time.localtime().tm_gmtoff // 60, 'synced': len(ntp) > 3 and ntp[-1] == 'Normal' and ntp[2] != '0',
            'failed': failed, 'update': maj, 'ssh': {'mode': ssh_mode(), 'keys': ssh_keys()}}


def updating():
    return run('systemctl', 'is-active', MAJ_UNIT).stdout.strip() in ('active', 'activating')


def root_password(req):
    new = text(req, 'password', 128, empty=False)
    if len(new) < 8:
        raise Refused('8 caractères au moins')
    r = run('chpasswd', input=f'root:{new}\n')
    if r.returncode:
        log('chpasswd :', r.stderr.strip())
        raise Refused('Mot de passe refusé par le système')
    os.sync()
    log('Mot de passe root changé')
    return {}


def ssh_mode():
    if run('systemctl', 'is-active', 'ssh').stdout.strip() != 'active':
        return 'off'
    conf = run('sshd', '-T').stdout
    return 'all' if re.search(r'(?m)^passwordauthentication yes$', conf) else 'keys'


def ssh_keys():
    """Clés valables : [{id, name}]. Une ligne abîmée n'ouvre rien : ignorée."""
    out = []
    for ln in read(SSH_KEYS).splitlines():
        r = run('ssh-keygen', '-lf', '-', input=ln + '\n') if ln.strip() and not ln.startswith('#') else None
        if r and r.returncode == 0:
            _, digest, name = r.stdout.strip().split(' ', 2)
            out.append({'id': digest, 'name': name.rpartition(' (')[0]})
    return out


def ssh(req):
    mode = req.get('mode')
    if mode not in ('all', 'keys', 'off'):
        raise Refused('mode inconnu')
    if mode == 'off':
        run('systemctl', 'disable', '--now', 'ssh')
        log('SSH coupé')
        return system()
    if mode == 'keys' and not ssh_keys():
        raise Refused('Ajoute d\'abord une clé : sans elle, plus personne n\'entrerait')
    old = read(SSH_CONF)
    write(SSH_CONF, '# Écrit par la page Paramètres (lsb-config)\n' + (
        'PermitRootLogin yes\nPasswordAuthentication yes\n' if mode == 'all' else
        'PermitRootLogin prohibit-password\nPasswordAuthentication no\nKbdInteractiveAuthentication no\n'))
    os.makedirs('/run/sshd', exist_ok=True)     # absent quand le service est arrêté
    if run('sshd', '-t').returncode:
        write(SSH_CONF, old) if old else unlink(SSH_CONF)
        raise Refused('Réglage refusé par SSH')
    run('systemctl', 'enable', 'ssh')
    r = run('systemctl', 'reload-or-restart', 'ssh')
    if r.returncode or ssh_mode() != mode:
        log(r.stderr.strip())
        raise Refused('SSH ne prend pas ce réglage')
    log('SSH :', mode)
    return system()


def ssh_add(req):
    key = text({'key': req['key'].strip()} if isinstance(req.get('key'), str) else {}, 'key', 4000, empty=False)
    # ni options ni commande devant la clé
    r = run('ssh-keygen', '-lf', '-', input=key + '\n')
    if not re.match(r'(ssh-|ecdsa-|sk-)\S+ [A-Za-z0-9+/=]+( |$)', key) or r.returncode:
        raise Refused('Ce n\'est pas une clé publique (elle commence par ssh-ed25519 ou ssh-rsa)')
    if any(k['id'] == r.stdout.split()[1] for k in ssh_keys()):
        raise Refused('Cette clé est déjà enregistrée')
    os.makedirs(os.path.dirname(SSH_KEYS), mode=0o700, exist_ok=True)
    old = read(SSH_KEYS)
    write(SSH_KEYS, (old.rstrip('\n') + '\n' if old.strip() else '') + key + '\n', 0o600)
    log('Clé SSH ajoutée')
    return system()


def ssh_del(req):
    keys = ssh_keys()
    if not any(k['id'] == req.get('id') for k in keys):
        raise Refused('Clé inconnue')
    if len(keys) == 1 and ssh_mode() == 'keys':
        raise Refused('C\'est la dernière clé : autorise d\'abord le mot de passe')
    keep = []
    for ln in read(SSH_KEYS).splitlines():
        r = run('ssh-keygen', '-lf', '-', input=ln + '\n') if ln.strip() else None
        if not (r and r.returncode == 0 and r.stdout.split()[1] == req['id']):
            keep.append(ln)
    write(SSH_KEYS, '\n'.join(keep) + '\n', 0o600)
    log('Clé SSH retirée')
    return system()


def timezone(req):
    zone = text(req, 'zone', 64, empty=False)
    if not re.fullmatch(r'[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*', zone) or not os.path.isfile(f'{ZONES}/{zone}'):
        raise Refused('Fuseau horaire inconnu')
    if run('timedatectl', 'set-timezone', zone).returncode:
        raise Refused('Fuseau horaire refusé')
    time.tzset()
    run('systemctl', 'try-restart', 'lsb-display')      # l'heure de l'afficheur
    log('Fuseau horaire :', zone)
    return system()


def update(req):
    what = req.get('what')
    if what not in ('check', 'install', 'lms'):
        raise Refused('action inconnue')
    if updating():
        raise Refused('Une mise à jour est déjà en cours')
    if JOB.state()['running'] or JOB.state()['confirm']:
        raise Refused('Un changement de réseau est en cours')
    # hors de ce service : elle finit même s'il redémarre
    r = run('systemd-run', '-q', '--collect', f'--unit={MAJ_UNIT}', '-p', 'IOSchedulingClass=idle', '-p', 'Nice=10',
            '/usr/bin/python3', MAJ, what)
    if r.returncode:
        log(r.stderr.strip())
        raise Refused('La mise à jour ne se lance pas')
    time.sleep(0.5)
    return system()


def journal(_req):
    """Journal depuis le démarrage, sans aucun des secrets connus de la box."""
    hide = {nas_cred().get('password', ''), read('/etc/lsb/api.key').strip()}
    for u, _, _ in profiles():
        hide.add(nm('-s', '-g', '802-11-wireless-security.psk', 'con', 'show', u).stdout.strip())
    txt = run('journalctl', '-b', '-n', str(JOURNAL_LINES), '--no-pager', '-o', 'short-iso').stdout
    for h in sorted(filter(None, hide), key=len, reverse=True):
        txt = txt.replace(h, '***')
    return {'text': txt}


# ---------- service ----------

OPS = {'scan': scan, 'wifi': wifi, 'forget': forget, 'radio': set_radio, 'band': band, 'ip': ip,
       'keep': lambda _: JOB.close(True), 'undo': lambda _: JOB.close(False),
       'name': name, 'nas': nas, 'system': system, 'root': root_password, 'ssh': ssh, 'ssh_add': ssh_add,
       'ssh_del': ssh_del, 'timezone': timezone, 'update': update, 'journal': journal}


def answer(req):
    if not isinstance(req, dict):
        raise Refused('demande illisible')
    op = req.get('op')
    if op != 'status':
        if op not in OPS:
            raise Refused('action inconnue')
        r = OPS[op](req)
        if r is not None:
            return r
    return status()


def serve(conn):
    with conn:
        conn.settimeout(10)
        try:
            line = conn.makefile('r', encoding='utf-8').readline(8192)
            try:
                out = answer(json.loads(line))
            except Refused as e:
                out = {'error': str(e)}
            except ValueError:
                out = {'error': 'demande illisible'}
            except Exception as e:
                log('erreur :', repr(e))
                out = {'error': 'échec'}
            conn.settimeout(10)
            conn.sendall(json.dumps(out, ensure_ascii=False).encode() + b'\n')
        except OSError:
            pass                            # lsb-api n'attend plus


def main():
    if os.path.exists(RADIO_FILE):          # coupure jamais confirmée
        log('Wi-Fi remis : sa coupure n\'avait pas été confirmée')
        nm('radio', 'wifi', 'on')
        unlink(RADIO_FILE)
    unlink(PENDING)
    unlink(SOCK)
    srv = socket.socket(socket.AF_UNIX)
    os.umask(0o077)
    srv.bind(SOCK)
    srv.listen(8)
    log('Prêt')
    while True:
        conn, _ = srv.accept()
        threading.Thread(target=serve, args=(conn,), daemon=True).start()


if __name__ == '__main__':
    sys.exit(main())
