// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Orefie
/* LOSSLESS SOUND BOX — service worker de la page web (appli installée).
 * Fichiers de la page : réseau d'abord (une mise à jour de la box se voit tout
 * de suite), copie locale si la box ne répond pas. L'API et LMS (/lms/) ne
 * passent jamais par ici : toujours en direct. */
'use strict';
const CACHE = 'lsb-v8';
const SHELL = ['/', '/index.html', '/app.css', '/app.js', '/manifest.webmanifest',
               '/fonts/Montserrat-Medium.ttf', '/fonts/Montserrat-SemiBold.ttf', '/icons/icon-192.png'];
const API = ['/lms/', '/pair', '/bt', '/system', '/output', '/audio', '/radio', '/fav', '/clients',
             '/admin', '/settings', '/config', '/backup'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin
      || API.some(p => url.pathname.startsWith(p))) return;
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok) {
      const copy = r.clone();
      caches.open(CACHE).then(c => c.put(e.request, copy));
    }
    return r;
  }).catch(() => caches.match(e.request, { ignoreSearch: true })));
});
