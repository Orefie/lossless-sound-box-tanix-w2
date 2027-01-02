#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — notice d'installation : captures, INSTALLATION.md et PDF.

Ouvre les vraies pages de l'image dans Chrome, avec des réponses d'exemple à la place
de la box, puis assemble la notice. Lancer : python fabriquer.py (Chrome et Pillow).
"""
import functools
import html
import http.server
import json
import os
import pathlib
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageChops

ICI = pathlib.Path(__file__).resolve().parent
BOX = ICI.parents[1] / 'box'
WEB = BOX / 'rootfs/usr/local/share/lsb/web'
CHROME = os.environ.get('CHROME', r'C:\Program Files\Google\Chrome\Application\chrome.exe')
IP = '192.168.1.50'

CONTROLE = [['Processeur', 'S905W2', True], ['Mémoire', '1,9 Go', True], ['Stockage interne', '15,8 Go', True],
            ['Wi-Fi', 'puce W1', True], ['Réseau', IP, True]]
CHOIX = {'role': 'serveur', 'nom': 'LSB', 'lsb': '', 'sortie': 'HDMI', 'volume': 'ampli'}
# page d'installation : (étape renvoyée par /avance, geste à faire pour arriver à l'écran)
INSTALL = {
    'code': ('aucune', "ecranCode(); document.getElementById('code').value = '4827';"),
    'controle': ('aucune', ''),
    'role': ('aucune', "choix.role = 'serveur'; ecranRole();"),
    'nom': ('aucune', "choix.role = 'serveur'; choix.nom = 'LSB'; ecranNom();"),
    'sortie': ('aucune', "choix.role = 'serveur'; ecranSortie();"),
    'pret': ('aucune', f'Object.assign(choix, {json.dumps(CHOIX)}); ecranResume();'),
    'avance': ('cours', ''),
    'fini': ('finie', ''),
}
# page Paramètres : élément à montrer
PARAM = {'connexion': 'login', 'motdepasse': 'change', 'nas': 'p-musique'}

ETAPES = [
    ('Préparer la clé', [], [
        'Prendre une clé USB d\'au moins 8 Go. **Tout son contenu sera effacé.**',
        'Écrire `LOSSLESS-SOUND-BOX-1.4.1.img.xz` dessus avec balenaEtcher ou Rufus (mode image DD), sans le décompresser.',
        'Si Windows propose de formater la clé, répondre **Annuler**.']),
    ('Démarrer sur la clé', [], [
        'Débrancher la box. Brancher la clé, le **câble réseau**, et un écran si possible.',
        '**Box encore sous Android** : appuyer sur le bouton au fond de la prise jack avec une allumette (rien de métallique), rebrancher l\'alimentation sans lâcher, puis relâcher quand la box démarre.',
        '**Box déjà sous LOSSLESS SOUND BOX** : rebrancher, sans toucher au bouton.',
        'La façade fait défiler l\'adresse de la box, puis « CodE » et 4 chiffres. L\'écran les affiche aussi.']),
    ('Ouvrir la page', ['code', 'controle'], [
        'Sur un téléphone du même réseau, ouvrir `http://` suivi de l\'adresse, et taper le code.',
        'La box se contrôle elle-même. Une ligne marquée ✕ arrête l\'installation, sans rien modifier.']),
    ('Faire ses choix', ['role', 'nom', 'sortie'], [
        '**Serveur** pour une première box, **Lecteur** pour jouer la musique d\'une autre, **Système seul** pour un Debian nu.',
        'Si le son sort par **HDMI**, une question de plus demande qui règle le volume. « L\'ampli ou la télé » envoie le son à pleine puissance : **baisser d\'abord le volume de l\'appareil**.']),
    ('Installer', ['pret', 'avance', 'fini'], [
        '**Point de non-retour** : le bouton bleu, appuyé deux fois, efface toute la mémoire interne.',
        'Compter environ 2 minutes. **Ne débrancher ni la box, ni la clé, ni le réseau.**',
        'À la fin : « Éteindre la box », attendre 10 secondes, débrancher, **retirer la clé**, rebrancher.']),
    ('Première connexion', ['connexion', 'motdepasse', 'nas'], [
        'Une minute après, ouvrir `http://` et l\'adresse de la box, puis les **Paramètres**.',
        'Identifiant `admin`, mot de passe `lossless`. La box en demande aussitôt un nouveau.',
        'Musique sur un NAS : Paramètres, Musique, remplir le partage, puis « Analyser la musique ». Sur une clé USB : la brancher suffit.']),
]
PANNES = [
    ('La façade affiche « CAbL »', 'pas de réseau : vérifier le câble'),
    ('Android démarre au lieu de la clé', 'recommencer avec le bouton du jack'),
    ('« L\'installation s\'est arrêtée »', 'garder la clé branchée, lire le message, puis « Revenir aux choix »'),
    ('La box ne démarre plus', 'rebrancher la clé et réinstaller : le programme de démarrage de la box n\'est jamais modifié'),
    ('Mot de passe oublié', 'bouton du jack pendant 15 s, jusqu\'à « PASS » : retour à `lossless`'),
]


def page_install(nom):
    etat, geste = INSTALL[nom]
    rep = {'/avance': {'etat': etat, 'pas': 4, 'total': 6, 'texte': '', 'role': 'serveur'},
           '/etat': {'controle': CONTROLE, 'choix': {}}, '/choix': {'choix': CHOIX}}
    t = (BOX / 'installeur/page.html').read_text(encoding='utf-8').replace('location.hostname', f"'{IP}'")
    faux = f'<script>const REP = {json.dumps(rep)}; window.fetch = async u => new Response(JSON.stringify(REP[u]));</script>'
    t = t.replace('<script>', faux + '<script>', 1)
    return t.replace('</body>', f'<script>setTimeout(() => {{ {geste} }}, 300);</script></body>')


def page_param(nom):
    t = (WEB / 'parametres.html').read_text(encoding='utf-8')
    t = re.sub(r'<script.*?</script>', '', t, flags=re.S)
    montre = (f"<script>for (let e = document.getElementById('{PARAM[nom]}'); e && e !== document.body; e = e.parentElement) e.hidden = false;"
              "if (document.getElementById('all').hidden === false) { document.getElementById('home').hidden = true; document.getElementById('audio').hidden = true;"
              "document.getElementById('back').hidden = false; document.getElementById('title').textContent = 'Musique'; }</script>")
    return t.replace('</body>', montre + '</body>')


class Serveur(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        nom = self.path.strip('/')
        if nom not in INSTALL and nom not in PARAM:
            return super().do_GET()
        corps = (page_install if nom in INSTALL else page_param)(nom).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


def chrome(*args):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profil:
        subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={profil}',
                        '--virtual-time-budget=5000', *args], check=True, timeout=60, stderr=subprocess.DEVNULL)


def capture(port, nom):
    f = ICI / f'{nom}.png'
    chrome('--window-size=500,1000', '--force-device-scale-factor=1.5', f'--screenshot={f}', f'http://127.0.0.1:{port}/{nom}')
    im = Image.open(f).convert('RGB')
    bas = ImageChops.difference(im, Image.new('RGB', im.size, im.getpixel((2, im.height - 3)))).getbbox()[3]
    im.crop((0, 0, im.width, min(im.height, bas + 24))).quantize(128).save(f, optimize=True)


def en_html(t):
    t = t.replace('« ', '«\u00a0').replace(' »', '\u00a0»')
    t = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', html.escape(t, quote=False))
    return re.sub(r'`(.+?)`', r'<code>\1</code>', t)


CSS = '''@page { size: A4; margin: 14mm 15mm; } @font-face { font-family: M; src: url(%s/Montserrat-Medium.ttf); }
@font-face { font-family: M; font-weight: 700; src: url(%s/Montserrat-SemiBold.ttf); }
body { font: 10pt/1.45 M; color: #1b232b; margin: 0; } h1 { font-size: 21pt; margin: 0; } .s { color: #5d6873; margin: 0 0 12px; }
section { break-inside: avoid; margin: 0 0 14px; } h2 { font-size: 13pt; margin: 0 0 4px; color: #1267ab; }
ul { margin: 0 0 8px; padding-left: 18px; } li { margin: 2px 0; } code { background: #eef2f5; padding: 0 3px; border-radius: 3px; }
.c { display: flex; gap: 12px; align-items: flex-start; } .c img { width: 31%%; border-radius: 8px; }
table { border-collapse: collapse; width: 100%%; } td { border-bottom: 1px solid #d5dce2; padding: 4px 6px; vertical-align: top; }'''


def assembler():
    md = ['# Installer LOSSLESS SOUND BOX', '', 'Pour box TV Tanix W2 (Amlogic S905W2, Wi-Fi W1).', '']
    h = ['<h1>Installer LOSSLESS SOUND BOX</h1><p class="s">Tanix W2 (Amlogic S905W2, Wi-Fi W1) · image 1.4.1 · par Orefie</p>']
    for i, (titre, images, lignes) in enumerate(ETAPES, 1):
        md += [f'## {i}. {titre}', '', *(f'- {l}' for l in lignes), '']
        if images:
            md += ['<p>' + ' '.join(f'<img src="{n}.png" width="250" alt="Écran : {n}">' for n in images) + '</p>', '']
        h.append(f'<section><h2>{i}. {titre}</h2><ul>' + ''.join(f'<li>{en_html(l)}</li>' for l in lignes) + '</ul><div class="c">'
                 + ''.join(f'<img src="{n}.png">' for n in images) + '</div></section>')
    md += ['## En cas de souci', '', '| Ce qu\'on voit | Que faire |', '|---|---|', *(f'| {a} | {b} |' for a, b in PANNES), '',
           'Captures faites avec des valeurs d\'exemple.', '']
    h.append('<section><h2>En cas de souci</h2><table>' + ''.join(f'<tr><td><b>{en_html(a)}</b></td><td>{en_html(b)}</td></tr>' for a, b in PANNES)
             + '</table><p class="s">Captures faites avec des valeurs d\'exemple.</p></section>')
    (ICI / 'INSTALLATION.md').write_text('\n'.join(md), encoding='utf-8', newline='\n')
    fonts = (WEB / 'fonts').as_uri()
    src = ICI / '_notice.html'
    src.write_text(f'<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><title>Installer LOSSLESS SOUND BOX</title><style>{CSS % (fonts, fonts)}</style>{"".join(h)}</html>', encoding='utf-8')
    chrome('--no-pdf-header-footer', '--allow-file-access-from-files', f'--print-to-pdf={ICI / "Installer_LOSSLESS_SOUND_BOX.pdf"}', src.as_uri())
    src.unlink()


if __name__ == '__main__':
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Serveur, directory=WEB))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    with ThreadPoolExecutor(4) as p:
        list(p.map(functools.partial(capture, s.server_port), [*INSTALL, *PARAM]))
    s.shutdown()
    assembler()
    print('notice faite')
