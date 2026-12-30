#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — captures de l'interface et bannière du README.

Ouvre la vraie page web de la box dans Chrome, avec une bibliothèque inventée à la place
de la box. Lancer : python fabriquer.py (Chrome et Pillow).
"""
import base64
import functools
import http.server
import json
import os
import pathlib
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

ICI = pathlib.Path(__file__).resolve().parent
WEB = ICI.parents[1] / 'box/rootfs/usr/local/share/lsb/web'
CHROME = os.environ.get('CHROME', r'C:\Program Files\Google\Chrome\Application\chrome.exe')

# écran : (page de départ, geste une fois la page chargée)
ECRANS = {
    'lecture': ('home', ''),
    'sorties': ('io', ''),
    'favoris': ('favs', ''),
    'radios': ('radios', ''),
    'bibliotheque': ('lib', ''),
    'albums': ('lib', "openAlbums(1, 'Les Heures Bleues', 'home');"),
    'album': ('lib', "openAlbums(1, 'Les Heures Bleues', 'home'); setTimeout(() => document.querySelectorAll('.album')[2].click(), 600);"),
    'file': ('home', 'openQueue();'),
    'ampli': ('settings', "setEnter('audio');"),
    'systeme': ('settings', "setEnter('sys');"),
}
# page Paramètres : (rubrique, geste une fois la page chargée)
A_PARTIR = "for (const s of document.querySelectorAll('.page:not([hidden]) section')) { if (s.querySelector('h2').textContent === '%s') break; s.hidden = true; }"
PARAM = {
    'parametres': ('', ''),
    'param-reseau': ('reseau', ''),
    'param-musique': ('musique', ''),
    'param-afficheur': ('commandes', ''),
    'param-touches': ('commandes', "document.querySelector('#p-commandes details').open = true; " + A_PARTIR % 'Télécommande'),
    'param-appareils': ('appareils', ''),
    'param-systeme': ('systeme', ''),
    'param-acces': ('systeme', A_PARTIR % 'Date et heure'),
    'param-marche': ('box', ''),
}
# bannière : les écrans, de gauche à droite
BANNIERE = ['albums', 'sorties', 'lecture', 'radios', 'ampli']

FAUX = r'''
navigator.serviceWorker.register = async () => {};     // pas de cache entre deux captures
localStorage.setItem('lsb-token', 'exemple'); localStorage.setItem('lsb-name', 'Mon téléphone');
const M = '02:4c:53:42:00:0', TITRE = 'Dernier soleil';
const ALBUMS = [['Marée basse', 2014, 0], ['Phare', 2016, 1], ['Dunes', 2018, 2], ['Nuit polaire', 2020, 3], ['Canopée', 2022, 4],
  ['Lignes', 2023, 5], ['Orage', 2024, 6], ['Aurore', 2025, 7]];
const GENRES = ['Ambient', 'Blues', 'Chanson française', 'Classique', 'Electro', 'Folk', 'Funk', 'Hip-Hop', 'Indie', 'Jazz', 'Metal',
  'New Wave', 'Pop', 'Reggae', 'Rock', 'Soul', 'Trip-Hop', 'World'];
const FILE = [[TITRE, 'Les Heures Bleues', 278], ['Grand large', 'Les Heures Bleues', 247], ['Sable chaud', 'Les Heures Bleues', 312],
  ['Minuit, quai 4', 'Trio Lanterne', 284], ['Verre dépoli', 'Trio Lanterne', 221], ['Petite pluie', 'Mina Corvel', 195],
  ['Les toits', 'Mina Corvel', 263], ['Signal faible', 'Ondes Courtes', 338], ['Retour de nuit', 'Ondes Courtes', 402]];
const FAVS = [['Dunes', 'db:album.1', 2], ['Jazz de minuit', 'http://exemple/1', 'r0'], ['Trio Lanterne', 'db:contributor.1', 5],
  ['Grand large', 'file:1', 0], ['Dimanche matin', 'playlist:1', 7], ['Horizon Ambient', 'http://exemple/2', 'r3'], ['Aurore', 'db:album.2', 6]];
const RADIOS = ['Jazz de minuit', 'Grand Orchestre', 'Radio Vinyle', 'Horizon Ambient', 'Pulsation', 'Café Folk', 'Basse Fréquence', 'Rock Atelier', 'Bossa Soleil'];
// pochettes et logos dessinés ici
const POCHETTES = [
  '<rect width="300" height="300" fill="#0d3b66"/><circle cx="210" cy="95" r="42" fill="#faf0ca"/><path d="M0 190q75-40 150 0t150 0v110H0z" fill="#1f6f8b"/><path d="M0 225q75-35 150 0t150 0v75H0z" fill="#99d5c9"/>',
  '<rect width="300" height="300" fill="#22223b"/><path d="M150 90 300 20v110z" fill="#f2e9a0" opacity=".75"/><path d="M130 100h40l18 160h-76z" fill="#e63946"/><path d="M122 165h56l4 34h-64z" fill="#f1faee"/><rect x="128" y="72" width="44" height="30" fill="#f2e9a0"/><rect y="258" width="300" height="42" fill="#121225"/>',
  '<rect width="300" height="300" fill="#ffb562"/><circle cx="95" cy="90" r="38" fill="#fff3d6"/><path d="M0 200Q90 110 180 190T300 150v150H0z" fill="#f87474"/><path d="M0 245q100-70 190-10t110-20v85H0z" fill="#8c3b4a"/>',
  '<defs><linearGradient id="a" x2="1" y2="1"><stop stop-color="#0b132b"/><stop offset="1" stop-color="#1c2541"/></linearGradient></defs><rect width="300" height="300" fill="url(#a)"/><path d="M-10 170Q80 40 160 120T310 60" stroke="#5bf0c0" stroke-width="26" fill="none" opacity=".55"/><path d="M-10 200Q90 80 170 150T310 95" stroke="#7b6cf6" stroke-width="16" fill="none" opacity=".6"/><path d="m0 300 70-95 50 55 60-85 120 125z" fill="#e8f1f2"/>',
  '<rect width="300" height="300" fill="#132a13"/><circle cx="80" cy="110" r="90" fill="#31572c"/><circle cx="220" cy="90" r="100" fill="#4f772d"/><circle cx="150" cy="215" r="110" fill="#90a955"/><circle cx="150" cy="150" r="34" fill="#ecf39e"/>',
  '<rect width="300" height="300" fill="#f4f1de"/><g stroke-width="16"><path d="M40 0v300" stroke="#e07a5f"/><path d="M85 0v300" stroke="#3d405b"/><path d="M130 0v210" stroke="#81b29a"/><path d="M175 60v240" stroke="#f2cc8f"/><path d="M220 0v300" stroke="#3d405b"/><path d="M265 0v170" stroke="#e07a5f"/></g>',
  '<rect width="300" height="300" fill="#2b2d42"/><path d="M0 0h300v120Q220 170 150 125T0 135z" fill="#8d99ae"/><path d="m165 95-60 95h45l-25 85 85-115h-50l35-65z" fill="#ffd60a"/>',
  '<defs><linearGradient id="b" x2="0" y2="1"><stop stop-color="#3a0ca3"/><stop offset=".55" stop-color="#f72585"/><stop offset="1" stop-color="#ffba08"/></linearGradient></defs><rect width="300" height="300" fill="url(#b)"/><circle cx="150" cy="215" r="62" fill="#fff1c9"/><rect y="215" width="300" height="85" fill="#240046"/><path d="M60 240h180M95 262h110M122 282h56" stroke="#ffba08" stroke-width="7"/>'];
const TEINTES = ['#3aa6f8', '#e07a5f', '#81b29a', '#7b6cf6', '#f72585', '#f2a541', '#2ec4b6', '#e63946', '#90a955'];
const barres = n => [0, 1, 2, 3, 4].map(k => { const h = 50 + (n * 37 + k * 61) % 130; return `<rect x="${58 + k * 40}" y="${150 - h / 2}" width="24" height="${h}" rx="12" fill="#fff"/>`; }).join('');
const svg = s => new Response(new Blob([`<svg xmlns="http://www.w3.org/2000/svg" width="300" height="300" viewBox="0 0 300 300">${s}</svg>`], { type: 'image/svg+xml' }));
const pochette = n => svg(POCHETTES[n % 8]);
const logo = n => svg(`<rect width="300" height="300" fill="${TEINTES[n % 9]}"/>${barres(n + 1)}`);
const js = o => new Response(JSON.stringify(o));
const piste = { title: TITRE, artist: 'Les Heures Bleues', album: 'Aurore', type: 'flc', bitrate: '4394Kbps VBR', samplerate: 192000, samplesize: 24,
  duration: 278, coverid: 'p7', url: 'file:exemple' };
function lms(c) {
  if (c[0] === 'players') return { players_loop: ['HDMI', 'USB', 'Jack', 'Optique'].map((n, i) => (
    { playerid: M + (i + 1), name: 'LSB ' + n, connected: 1, isplaying: +!i, power: +!i })) };
  if (c[0] === 'status' && c[1] === '-') return { mode: 'play', power: 1, time: 112, duration: 278, 'mixer volume': 62, playlist_loop: [piste] };
  if (c[0] === 'status') return { playlist_tracks: FILE.length, playlist_cur_index: 0,
    playlist_loop: FILE.map(([title, artist, duration]) => ({ title, artist, duration })) };
  if (c[0] === 'favorites') return { exists: 1, index: 0 };
  if (c[0] === 'genres') return { genres_loop: GENRES.map((genre, id) => ({ id, genre })) };
  if (c[0] === 'albums') return { albums_loop: ALBUMS.map(([album, year, n]) => ({ id: n, album, year, artwork_track_id: 'p' + n, favorites_url: 'db:' + n })) };
  return {};
}
window.fetch = async (u, o = {}) => {
  if (u.startsWith('/lms/jsonrpc')) return js({ result: lms(JSON.parse(o.body).params[1]) });
  if (u.startsWith('/lms/music/p')) return pochette(+u[12]);
  if (u.startsWith('/radio/logo')) { const k = new URLSearchParams(u.split('?')[1]).get('u'); return k[0] === 'r' ? logo(+k.slice(1)) : pochette(+k); }
  if (u === '/bt') return js({ pairing: 0, devices: [{ mac: 'x', name: 'Mon téléphone', connected: false }], now: null, output: M + '1', source: 'lms' });
  if (u === '/fav') return js({ items: FAVS.map(([name, url, i]) => ({ name, url, image: String(i) })) });
  if (u === '/radio') return js({ mine: RADIOS.map((name, i) => ({ name, url: 'http://exemple/' + i, logo: 'r' + i })) });
  if (u === '/audio') return js({ amp_on: true, level: -34, vol_max: -20, standby_min: 15, wake: true });
  if (u === '/system') return js({ temp: 51, uptime: 12 * 86400 + 5 * 3600, mem_used: 612, mem_total: 1959, disk_free: 9216, disk_total: 13926,
    wifi: -52, lms: '9.1.1', os: 'Debian 13', kernel: '6.18.71-LSB-1.4' });
  return js({});
};
'''

FAUX_PARAM = r'''
sessionStorage.setItem('lsb-admin', 'exemple');
const js = o => new Response(JSON.stringify(o)), NOW = Date.UTC(2026, 11, 30, 19, 15) / 1000;
const TOUCHES = Object.fromEntries(['ok', 'up', 'down', 'left', 'right', 'volup', 'voldown', 'mute', 'home', ...'1234567890'].map(k => ['key_' + k, k]));
const SYSTEME = { now: NOW, offset: 60, synced: true, timezone: 'Europe/Paris', failed: [], ssh: { mode: 'keys', keys: [{ id: 'SHA256:exempleexempleexemple', name: 'mon-pc' }] },
  update: { running: false, ok: true, what: 'check', checked: NOW - 600, lms: {}, packages: [
    { name: 'openssl', from: '3.5.1-1', to: '3.5.1-1+deb13u1' }, { name: 'curl', from: '8.14.1-2', to: '8.14.1-2+deb13u1' },
    { name: 'tzdata', from: '2026a-0', to: '2026c-0' }] } };
const REP = {
  '/settings': { display: { day: 5, night: 1, from: 22, to: 7 }, remote: { vol_step: 2, key_menu: 'none', key_back: 'none', key_mouse: 'none', key_delete: 'stop', ...TOUCHES },
    bluetooth: { enabled: true, name: 'LOSSLESS BOX' } },
  '/audio': { amp_on: true, level: -34, vol_max: -20, standby_min: 15, wake: true },
  '/bt': { pairing: 0, devices: [{ mac: 'a', name: 'Mon téléphone', connected: true, playing: true }, { mac: 'b', name: 'Tablette du salon', connected: false }] },
  '/clients': { clients: [{ id: 1, name: 'Mon téléphone', added: NOW - 9 * 86400 }, { id: 2, name: 'Home Assistant', added: NOW - 5 * 86400 }], request: null },
  '/system': { temp: 51, uptime: 12 * 86400 + 5 * 3600, disk_free: 9216, wifi: -52, lms: '9.1.1', os: 'Debian 13', kernel: '6.18.71-LSB-1.4' },
  '/config': { name: 'LSB', job: {}, nas: { share: '//192.168.1.20/musique', user: 'lecture', password: true, mounted: true },
    wlan0: { enabled: true, connected: true, ssid: 'Maison', mhz: 5500, band: '', known: ['Maison', 'Atelier'], address: '192.168.1.50', prefix: 24, method: 'auto', gateway: '192.168.1.1', dns: '192.168.1.1' },
    eth0: { connected: false, address: '', prefix: 24, method: 'auto', gateway: '', dns: '' } } };
window.fetch = async (u, o = {}) => js(u === '/config' && o.body ? SYSTEME : REP[u] || {});
'''

CSS = '''@font-face { font-family: M; src: url(/fonts/Montserrat-Medium.ttf); } @font-face { font-family: M; font-weight: 700; src: url(/fonts/Montserrat-SemiBold.ttf); }
* { box-sizing: border-box; } body { margin: 0; width: 1600px; height: 860px; overflow: hidden; font-family: M; color: #fff; text-align: center;
background: radial-gradient(900px 520px at 50% 62%, #1d5c94 0, transparent 70%), linear-gradient(160deg, #0a0e12, #131c26 60%, #0a0e12); }
h1 { font-size: 58px; letter-spacing: 9px; margin: 44px 0 6px; } p { font-size: 23px; color: #9fc9ee; margin: 0; }
img { position: absolute; border-radius: 26px; border: 7px solid #05070a; outline: 1.5px solid #3b4a58; box-shadow: 0 26px 60px #000b; }'''
# place de chaque écran de la bannière : centre, haut, largeur, rotation, plan
PLACES = [(215, 300, 262, -7, 1), (492, 248, 306, -3, 2), (800, 188, 356, 0, 3), (1108, 248, 306, 3, 2), (1385, 300, 262, 7, 1)]


def page(nom):
    if nom == 'banniere':
        images = ''.join(f'<img src="/{n}.png" style="left:{x - w // 2}px;top:{y}px;width:{w}px;transform:rotate({r}deg);z-index:{z}">'
                         for n, (x, y, w, r, z) in zip(BANNIERE, PLACES))
        return (f'<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><style>{CSS}</style><h1>LOSSLESS SOUND BOX</h1>'
                f'<p>Votre musique, intacte jusqu&rsquo;à l&rsquo;ampli</p>{images}</html>')
    param = nom in PARAM
    depart, geste = (PARAM if param else ECRANS)[nom]
    base = 'parametres' if param else 'app'
    t = (WEB / ('parametres.html' if param else 'index.html')).read_text(encoding='utf-8')
    css = re.sub(r'url\(["\']?/?(fonts/[^)"\']+)["\']?\)', lambda m: 'url(data:font/ttf;base64,' + base64.b64encode((WEB / m[1]).read_bytes()).decode() + ')',
                 (WEB / f'{base}.css').read_text(encoding='utf-8'))
    assert 'base64' in css
    t = t.replace(f'<link rel="stylesheet" href="{base}.css">', f'<style>{css}</style>')     # polices prêtes dès le départ
    return t.replace(f'<script src="{base}.js"></script>', f"<script>location.hash = '{depart}';{FAUX_PARAM if param else FAUX}</script><script src=\"{base}.js\"></script>"
                     f'<script>setTimeout(() => {{ {geste} }}, 900);</script>')


class Serveur(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        nom = self.path.split('?')[0].strip('/')
        if nom in ECRANS or nom in PARAM or nom == 'banniere':
            corps, genre = page(nom).encode(), 'text/html; charset=utf-8'
        elif nom.endswith('.png') and (ICI / pathlib.Path(nom).name).exists():
            corps, genre = (ICI / pathlib.Path(nom).name).read_bytes(), 'image/png'
        else:
            return super().do_GET()
        self.send_response(200)
        self.send_header('Content-Type', genre)
        self.send_header('Content-Length', str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)


def capture(port, nom, taille='720,1280'):
    zoom = '1'
    if nom in PARAM:                                    # même format que les autres : 720 x 1280
        taille, zoom = '540,960', '1.33334'
    f = ICI / f'{nom}.png'
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profil:
        subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={profil}', '--virtual-time-budget=4000',
                        f'--window-size={taille}', f'--force-device-scale-factor={zoom}', f'--screenshot={f}', f'http://127.0.0.1:{port}/{nom}'],
                       check=True, timeout=60, stderr=subprocess.DEVNULL)
    Image.open(f).convert('RGB').save(f, optimize=True)


if __name__ == '__main__':
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Serveur, directory=WEB))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    with ThreadPoolExecutor(4) as p:
        list(p.map(functools.partial(capture, s.server_port), [*ECRANS, *PARAM]))
    capture(s.server_port, 'banniere', '1600,860')
    s.shutdown()
    print('captures faites')
