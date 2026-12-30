#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — mises à jour, lancées depuis la page Paramètres.

  lsb-maj.py check      cherche les mises à jour (Debian et LMS)
  lsb-maj.py install    installe celles de Debian
  lsb-maj.py lms        installe la dernière version de LMS, base copiée avant

Toujours dans l'unité « lsb-maj » (systemd-run, par lsb-config) : elle continue
si la page se ferme ou si lsb-config redémarre. L'avancement est dans STATE.

Le noyau, le DTB et le démarrage sont ceux de la box (veille, Wi-Fi, bouton du
jack) : une mise à jour qui voudrait y toucher est refusée en entier.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

STATE = '/run/lsb/maj.json'
LMS_REPO = 'https://lms-community.github.io/lms-server-repository/servers.json'
LMS_DIR = '/var/lib/squeezeboxserver'
LMS_SAVE = '/var/lib/lsb-config/lms-avant-maj'
DEB = '/var/cache/apt/archives/lsb-lms.deb'
UENV = '/boot/uEnv.txt'
FORBIDDEN = re.compile(r'linux-(image|dtb|headers|modules|u-boot)|armbian-(bsp|firmware|config)|u-boot(?!-tools)|initramfs-tools|dracut')
FREE_MB = 700
APT = ['apt-get', '-y', '-o', 'DPkg::Lock::Timeout=60', '-o', 'Acquire::http::Timeout=20', '-o', 'Acquire::Retries=2',
       '-o', 'Dpkg::Options::=--force-confdef', '-o', 'Dpkg::Options::=--force-confold']
ENV = {**os.environ, 'LC_ALL': 'C.UTF-8', 'DEBIAN_FRONTEND': 'noninteractive', 'APT_LISTCHANGES_FRONTEND': 'none'}


class Failed(Exception):
    """Échec, avec la raison à afficher."""


state = {}


def save(**new):
    state.update(new)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + '.tmp', 'w') as f:
        json.dump(state, f)
    os.replace(STATE + '.tmp', STATE)


def run(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, env=ENV)


def apt(first, last, *args):
    """apt-get en suivant son avancement, ramené entre first et last %."""
    r, w = os.pipe()
    p = subprocess.Popen([*APT, '-o', f'APT::Status-Fd={w}', *args], pass_fds=(w,), env=ENV,
                         stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    os.close(w)
    with os.fdopen(r) as f:
        shown = -1
        for ln in f:                        # dlstatus:1:25.0:texte, pmstatus:paquet:50.0:texte
            m = re.match(r'(dl|pm)status:[^:]*:([\d.]+):', ln)
            if m:
                half = (last - first) / 2
                pct = round(first + float(m[2]) / 100 * half + (half if m[1] == 'pm' else 0))
                if pct != shown:
                    shown = pct
                    save(pct=pct)
    err = p.stderr.read()
    if p.wait():
        print(err.strip(), flush=True)
        if 'Could not resolve' in err or 'Failed to fetch' in err or 'Unable to fetch' in err:
            raise Failed('Serveurs de mise à jour injoignables')
        raise Failed('La mise à jour a échoué : télécharge le journal')
    if 'Failed to fetch' in err:            # « update » rend 0 même hors ligne
        raise Failed('Serveurs de mise à jour injoignables')


def plan():
    """Ce que ferait l'installation, sans rien installer : [{name, from, to}]."""
    r = run('apt-get', '-s', 'upgrade', '--with-new-pkgs')
    if r.returncode:
        print(r.stderr.strip(), flush=True)
        raise Failed('Paquets dans un état incohérent : télécharge le journal')
    out = []
    for ln in r.stdout.splitlines():
        m = re.match(r'Inst (\S+) (?:\[([^\]]*)\] )?\((\S+)', ln)
        if m:
            out.append({'name': m[1], 'from': m[2] or '', 'to': m[3]})
    return out


def lms_latest():
    with urllib.request.urlopen(LMS_REPO, timeout=15) as r:
        d = json.load(r)['latest']['debarm']
    if not d['url'].startswith('https://'):
        raise ValueError('adresse non sûre')
    return str(d['version']), d['url'], str(d.get('md5') or '')


def lms_now():
    return run('dpkg-query', '-W', '-f', '${Version}', 'lyrionmusicserver').stdout.strip()


def look():
    pk = plan()
    lms = {'now': lms_now(), 'new': ''}
    try:
        new = lms_latest()[0]
        if lms['now'] and run('dpkg', '--compare-versions', new, 'gt', lms['now']).returncode == 0:
            lms['new'] = new
    except (OSError, ValueError, KeyError) as e:
        print('LMS :', e, flush=True)
    save(packages=pk, blocked=sorted(p['name'] for p in pk if FORBIDDEN.match(p['name'])), lms=lms,
         checked=int(time.time()))


def check():
    apt(0, 90, 'update')
    look()
    n = len(state['packages'])
    return f"{n} mise{'s' if n > 1 else ''} à jour" if n else 'Tout est à jour'


def room():
    if shutil.disk_usage('/').free >> 20 < FREE_MB:
        raise Failed(f'Pas assez de place : il faut {FREE_MB} Mo libres')


def boot_files():
    """uEnv.txt et les fichiers qu'il fait démarrer : noyau, initramfs, DTB."""
    with open(UENV) as f:
        names = re.findall(r'^(?:LINUX|INITRD|FDT)=(/\S+)$', f.read(), re.M)
    if len(names) != 3:
        raise Failed('uEnv.txt inattendu : télécharge le journal')
    return [UENV, *('/boot' + n for n in names)]


def boot_sums():
    out = {}
    for p in boot_files():
        with open(p, 'rb') as f:
            out[p] = hashlib.file_digest(f, 'sha256').hexdigest()
    return out


def boot_same(before):
    os.sync()
    if boot_sums() != before:
        raise Failed('Le démarrage de la box a changé : ne la redémarre pas, télécharge le journal')


def install():
    room()
    before = boot_sums()
    if run('dpkg', '--configure', '-a').returncode:     # coupée la fois d'avant
        raise Failed('Paquets dans un état incohérent : télécharge le journal')
    apt(0, 10, 'update')
    pk = plan()
    bad = [p['name'] for p in pk if FORBIDDEN.match(p['name'])]
    if bad:
        raise Failed('Refusée, elle toucherait au noyau de la box : ' + ', '.join(bad))
    if not pk:
        look()
        return 'Tout est à jour'
    print('Mises à jour :', ', '.join(f"{p['name']} {p['from']} -> {p['to']}" for p in pk), flush=True)
    try:
        apt(10, 95, 'upgrade', '--with-new-pkgs')
    finally:
        boot_same(before)
    run('apt-get', 'clean')
    look()
    save(reboot=True)
    return f"{len(pk)} mise{'s' if len(pk) > 1 else ''} à jour installée{'s' if len(pk) > 1 else ''}. Redémarre la box quand tu veux."


def lms():
    room()
    before = boot_sums()
    version, url, md5 = lms_latest()
    if run('dpkg', '--compare-versions', version, 'gt', lms_now()).returncode:
        look()
        return 'LMS est à jour'
    try:
        with urllib.request.urlopen(url, timeout=30) as r, open(DEB, 'wb') as f:
            total, got, shown = int(r.headers.get('Content-Length') or 0), 0, 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
                got += len(chunk)
                if total and got * 50 // total != shown:
                    shown = got * 50 // total
                    save(pct=shown)
        with open(DEB, 'rb') as f:
            if (total and got != total) or (md5 and hashlib.file_digest(f, 'md5').hexdigest() != md5):
                raise Failed('Téléchargement de LMS incomplet')
        if run('dpkg-deb', '-f', DEB, 'Package').stdout.strip() != 'lyrionmusicserver':
            raise Failed('Ce fichier n\'est pas LMS')
        run('systemctl', 'stop', 'lyrionmusicserver')
        try:
            # base et réglages, LMS arrêté : une seule copie, la dernière
            shutil.rmtree(LMS_SAVE, ignore_errors=True)
            os.makedirs(LMS_SAVE, mode=0o700)
            for name in os.listdir(LMS_DIR + '/cache'):
                if re.fullmatch(r'library\.db(-wal|-shm)?', name):
                    shutil.copy2(f'{LMS_DIR}/cache/{name}', LMS_SAVE)
            shutil.copytree(LMS_DIR + '/prefs', LMS_SAVE + '/prefs')
            os.sync()
            save(pct=55)
            apt(55, 95, 'install', '--no-remove', DEB)
        finally:
            run('systemctl', 'start', 'lyrionmusicserver')
            boot_same(before)
    finally:
        if os.path.exists(DEB):
            os.unlink(DEB)
    look()
    return f'LMS {version} installé. L\'ancienne base est gardée sur la box.'


def main(what):
    try:
        with open(STATE) as f:              # garde la liste pendant une nouvelle recherche
            state.update(json.load(f))
    except (OSError, ValueError):
        pass
    save(what=what, pct=0, ok=None, msg='')
    try:
        ok, msg = True, {'check': check, 'install': install, 'lms': lms}[what]()
    except Failed as e:
        ok, msg = False, str(e)
    except Exception as e:
        print('erreur :', repr(e), flush=True)
        ok, msg = False, 'Échec : télécharge le journal'
    save(pct=100, ok=ok, msg=msg)
    print(msg, flush=True)
    return 0


if __name__ == '__main__':
    if sys.argv[1:] not in (['check'], ['install'], ['lms']):
        sys.exit(f'usage : {sys.argv[0]} check | install | lms')
    sys.exit(main(sys.argv[1]))
