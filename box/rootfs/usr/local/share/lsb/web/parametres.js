// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Orefie
/* LOSSLESS SOUND BOX — page Paramètres (lsb-api : /admin, /settings et les routes
 * de l'écran). Chaque réglage est enregistré dès qu'on le change. */
'use strict';
const $ = id => document.getElementById(id);
const SESSION = 'lsb-admin';
const POLL_MS = 2500, AWAY_MS = 10 * 60 * 1000, CONFIRM_MS = 5000;

const KEYS = [['ok', 'OK'], ['up', 'Haut'], ['down', 'Bas'], ['left', 'Gauche'], ['right', 'Droite'],
  ['volup', 'Volume +'], ['voldown', 'Volume −'], ['mute', 'Muet'], ['home', 'Accueil'], ['menu', 'Menu'],
  ['back', 'Retour'], ['mouse', 'Souris'], ['delete', 'Suppr.'], ...[...'1234567890'].map(n => [n, n])];
const ACTIONS = [['none', 'Rien'], ['ok', 'Lecture / pause'], ['stop', 'Arrêter la musique'],
  ['right', 'Morceau suivant'], ['left', 'Morceau précédent'], ['volup', 'Volume +'], ['voldown', 'Volume −'],
  ['mute', 'Muet'], ['home', 'Sortie suivante'], ['up', 'Favori suivant'], ['down', 'Favori précédent'],
  ...[...'123456789'].map(n => [n, 'Favori ' + n]), ['0', 'Lecture aléatoire'], ['power', 'Endormir la box']];

let token = sessionStorage.getItem(SESSION) || '';
let timer = null, lastTouch = Date.now(), toastTimer = null, busy = false;

function toast(txt) {
  $('toast').textContent = txt;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 3000);
}

/* œil au bout de chaque mot de passe : barré = caché */
const secrets = [...document.querySelectorAll('input[type=password]')].map(input => {
  const box = document.createElement('span'), eye = document.createElement('button');
  box.className = 'secret';
  eye.type = 'button';
  eye.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/><path class="bar" d="M4 4l16 16"/></svg>';
  const set = on => {
    input.type = on ? 'text' : 'password';
    eye.setAttribute('aria-pressed', on);
    eye.setAttribute('aria-label', on ? 'Cacher le mot de passe' : 'Afficher le mot de passe');
  };
  eye.onclick = () => set(input.type === 'password');
  input.autocapitalize = 'none';
  input.spellcheck = false;
  input.replaceWith(box);
  box.append(input, eye);
  set(false);
  return set;
});

function show(id) {
  for (const hide of secrets) hide(false);
  for (const x of ['login', 'change', 'all']) $(x).hidden = x !== id;
  $('logout').hidden = id === 'login';
  if (id !== 'all') { $('back').hidden = true; title(''); $('c-request').hidden = true; }
  if (id !== 'all') $('job').hidden = $('first').hidden = true;
  clearTimeout(timer);
}

function askLogin(msg = '') {
  token = '';
  sessionStorage.removeItem(SESSION);
  $('login-msg').textContent = msg;
  $('pass').value = '';
  show('login');
}

async function call(path, body) {
  let r;
  try {
    r = await fetch(path, { method: body ? 'POST' : 'GET', cache: 'no-store',
      headers: { 'X-LSB-Admin': token, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined });
  } catch (e) {
    throw new Error('Box injoignable');
  }
  const d = await r.json().catch(() => ({}));
  if (r.status === 403) {
    askLogin('Session fermée : reconnecte-toi.');
    throw new Error('Session fermée');
  }
  if (!r.ok) throw new Error(d.error || 'Refusé par la box');
  return d;
}

/* ---------- accueil et sous-pages : #reseau, #systeme… ---------- */

function title(txt) {
  $('title').textContent = txt || 'LOSSLESS SOUND BOX';
  $('title').classList.toggle('sub', !!txt);
}
const page = () => document.querySelector('.page:not([hidden])');
function route() {
  if ($('all').hidden) return;
  const id = location.hash.slice(1), at = [...document.querySelectorAll('.page')].find(p => p.id === 'p-' + id);
  for (const hide of secrets) hide(false);
  for (const p of document.querySelectorAll('.page')) p.hidden = p !== at;
  $('home').hidden = !!at;
  $('back').hidden = !at;
  title(at ? at.dataset.title : '');
  scrollTo(0, 0);
  if (id === 'systeme') system();
}
addEventListener('hashchange', () => { route(); if (page()) $('title').focus(); });
/* petite ligne sous chaque tuile ; warn : quelque chose à faire */
function hint(id, txt, warn = false) {
  $('h-' + id).textContent = txt;
  $('h-' + id).classList.toggle('warn', warn);
}

/* ---------- connexion et mot de passe ---------- */

$('login').onsubmit = async e => {
  e.preventDefault();
  try {
    const d = await call('/admin', { action: 'login', user: $('user').value, password: $('pass').value });
    token = d.token;
    sessionStorage.setItem(SESSION, token);
    $('login-msg').textContent = '';
    if (d.must_change) askChange(true); else open();
  } catch (err) {
    $('login-msg').textContent = err.message;
  }
};

function askChange(start) {
  $('change-why').hidden = !start;
  $('old-row').hidden = $('change-no').hidden = start;
  $('old').value = start ? $('pass').value : '';
  $('new1').value = $('new2').value = $('change-msg').textContent = '';
  show('change');
  (start ? $('new1') : $('old')).focus();
}

$('change').onsubmit = async e => {
  e.preventDefault();
  if ($('new1').value !== $('new2').value) {
    $('change-msg').textContent = 'Les deux mots de passe sont différents';
    return;
  }
  try {
    await call('/admin', { action: 'password', old: $('old').value, new: $('new1').value });
    for (const x of ['old', 'new1', 'new2', 'pass']) $(x).value = '';
    toast('Mot de passe enregistré');
    open();
  } catch (err) {
    $('change-msg').textContent = err.message;
  }
};
$('change-no').onclick = () => open();
$('change-go').onclick = () => askChange(false);
$('logout').onclick = async () => {
  await call('/admin', { action: 'logout' }).catch(() => {});
  askLogin();
};

/* ---------- réglages ---------- */

const options = list => list.map(([v, t]) => new Option(t, v));

/* enregistre, puis réaffiche ce que la box a gardé (même après un refus) */
async function send(path, body, render) {
  try {
    render(await call(path, body));
    toast('Enregistré');
  } catch (e) {
    toast(e.message);
    if (token) call(path).then(render).catch(() => {});
  }
}

function slider(id, out, unit, save) {
  const el = $(id), txt = () => { $(out).textContent = el.value + unit; };
  el.oninput = txt;
  el.onchange = () => save(+el.value);
  return v => { if (document.activeElement !== el || !el.matches(':active')) { el.value = v; txt(); } };
}

const setDisplay = d => send('/settings', { display: d }, renderSettings);
const setRemote = d => send('/settings', { remote: d }, renderSettings);
const setAudio = d => send('/audio', d, renderAudio);
const put = {
  day: slider('d-day', 'o-day', ' / 8', v => setDisplay({ day: v })),
  night: slider('d-night', 'o-night', ' / 8', v => setDisplay({ night: v })),
  step: slider('r-step', 'o-step', ' %', v => setRemote({ vol_step: v })),
  max: slider('a-max', 'o-max', ' dB', v => setAudio({ vol_max: v })),
};
const HOURS = [...Array(24).keys()].map(h => [h, h + ' h']);
for (const [id, k] of [['d-from', 'from'], ['d-to', 'to']]) {
  $(id).append(...options(HOURS));
  $(id).onchange = () => setDisplay({ [k]: +$(id).value });
}
for (const [k, name] of KEYS) {
  const row = document.createElement('label'), sel = document.createElement('select');
  row.className = 'key';
  sel.id = 'key-' + k;
  sel.append(...options(ACTIONS));
  sel.onchange = () => setRemote({ ['key_' + k]: sel.value });
  row.append(name, sel);
  $('keys').append(row);
}
$('a-standby').append(...options([[0, 'Jamais'], ...[5, 10, 15, 30, 60, 120, 240].map(m => [m, m + ' min'])]));
$('a-standby').onchange = () => setAudio({ standby_min: +$('a-standby').value });
$('a-wake').onchange = () => setAudio({ wake: $('a-wake').checked });

function renderSettings(s) {
  put.day(s.display.day);
  put.night(s.display.night);
  $('d-from').value = s.display.from;
  $('d-to').value = s.display.to;
  put.step(s.remote.vol_step);
  for (const [k] of KEYS) $('key-' + k).value = s.remote['key_' + k];
  $('b-on').checked = s.bluetooth.enabled;
  if (document.activeElement !== $('b-name')) $('b-name').value = s.bluetooth.name;
  $('bt-pair').disabled = !s.bluetooth.enabled;
  btOn = s.bluetooth.enabled;
  hint('commandes', `Luminosité ${s.display.day} le jour, ${s.display.night} la nuit`);
}
$('b-on').onchange = () => send('/settings', { bluetooth: { enabled: $('b-on').checked } }, renderSettings);
$('b-name').onchange = () => send('/settings', { bluetooth: { name: $('b-name').value.trim() || null } }, renderSettings);

function renderAudio(a) {
  put.max(a.vol_max);
  const sel = $('a-standby');                 // valeur choisie ailleurs (Home Assistant)
  if (![...sel.options].some(o => +o.value === a.standby_min)) sel.append(...options([[a.standby_min, a.standby_min + ' min']]));
  sel.value = a.standby_min;
  $('a-wake').checked = a.wake;
}

/* deux appuis pour ce qui ne se rattrape pas */
function confirmTwice(btn, run) {
  btn.onclick = () => {
    if (btn.classList.contains('sure')) {
      btn.classList.remove('sure');
      btn.textContent = btn.dataset.txt;
      return run();
    }
    btn.dataset.txt = btn.textContent;
    btn.textContent = 'Confirmer ?';
    btn.classList.add('sure');
    setTimeout(() => {
      if (!btn.classList.contains('sure')) return;
      btn.classList.remove('sure');
      btn.textContent = btn.dataset.txt;
    }, CONFIRM_MS);
  };
}
confirmTwice($('keys-reset'), () => setRemote(Object.fromEntries(KEYS.map(([k]) => ['key_' + k, null]))));

/* ---------- Bluetooth, téléphones, système ---------- */

const post = (path, body, render) => call(path, body).then(render).catch(e => toast(e.message));

/* liste refaite seulement si elle change : un bouton « Confirmer ? » n'est pas effacé */
function list(id, items, empty, label) {
  const sig = JSON.stringify(items);
  if ($(id).dataset.sig === sig) return;
  $(id).dataset.sig = sig;
  $(id).replaceChildren(...items.map(it => {
    const li = document.createElement('li'), txt = document.createElement('span'), sub = document.createElement('small');
    const btn = document.createElement('button');
    txt.textContent = it.name;
    sub.textContent = it.sub;
    txt.append(sub);
    btn.className = 'quiet';
    btn.textContent = label;
    btn.setAttribute('aria-label', `${label} ${it.name}`);
    confirmTwice(btn, it.run);
    li.append(txt, btn);
    return li;
  }));
  if (!items.length && empty) {
    const li = document.createElement('li');
    li.className = 'none';
    li.textContent = empty;
    $(id).append(li);
  }
}

let pairing = false, btOn = true;
function renderBt(b) {
  pairing = b.pairing > 0;
  const on = b.devices.filter(d => d.connected);
  hint('appareils', !btOn ? 'Bluetooth coupé' : on.length ? on.map(d => d.name).join(', ') : 'Aucun appareil connecté');
  $('bt-pair').textContent = pairing ? `Appairage ouvert (${b.pairing} s) : fermer` : 'Appairer un appareil';
  list('bt-list', b.devices.map(d => ({ name: d.name, run: () => post('/bt', { action: 'forget', mac: d.mac }, renderBt),
    sub: d.playing ? 'en lecture' : d.connected ? 'connecté' : 'non connecté' })), 'Aucun appareil', 'Oublier');
}
$('bt-pair').onclick = () => post('/bt', { action: pairing ? 'pair_stop' : 'pair' }, renderBt);

function renderClients(c) {
  list('c-list', c.clients.map(x => ({ name: x.name, id: x.id, run: () => post('/clients', { action: 'revoke', id: x.id }, renderClients),
    sub: 'associé le ' + new Date(x.added * 1000).toLocaleDateString('fr-FR') })), 'Aucun téléphone', 'Retirer');
  const box = $('c-request'), r = c.request;
  box.hidden = !r;
  if (!r || box.dataset.code === r.code) return;
  box.dataset.code = r.code;
  const code = document.createElement('b'), row = document.createElement('div');
  code.textContent = r.code;
  row.className = 'row';
  for (const [act, txt, cls] of [['refuse', 'Refuser', 'quiet'], ['accept', 'Autoriser', '']]) {
    const b = document.createElement('button');
    b.textContent = txt;
    b.className = cls;
    b.onclick = () => post('/clients', { action: act, code: r.code }, renderClients);
    row.append(b);
  }
  box.replaceChildren(`« ${r.name} » demande l'accès. Vérifie que son code est le même :`, code, row);
}

function renderSys(s) {
  const h = Math.floor(s.uptime / 3600), up = h >= 48 ? Math.floor(h / 24) + ' j' : h ? `${h} h ${Math.floor(s.uptime / 60) % 60} min` : Math.floor(s.uptime / 60) + ' min';
  hint('box', 'Allumée depuis ' + up);
  sysRows = [['Température', s.temp === null ? '--' : s.temp + ' °C'], ['Allumée depuis', up],
    ['Espace libre', (s.disk_free / 1024).toFixed(1).replace('.', ',') + ' Go'],
    ['Signal Wi-Fi', s.wifi === null ? 'non connecté' : s.wifi + ' dBm'], ['Lyrion (LMS)', s.lms || 'arrêté'],
    ['Système', s.os], ['Noyau', s.kernel]];
  drawSys();
}
let sysRows = [], failed = [];
function drawSys() {
  const rows = [...sysRows, ['Services en panne', failed.length ? failed.join(', ') : 'aucun']];
  $('sys').replaceChildren(...rows.flatMap(([k, v]) => {
    const dt = document.createElement('dt'), dd = document.createElement('dd');
    dt.textContent = k;
    dd.textContent = v;
    return [dt, dd];
  }));
}
const DONE = { sleep: 'La box s\'endort. Marche/Arrêt la réveille.', reboot: 'Redémarrage : environ une minute.', poweroff: 'La box s\'éteint.' };
for (const b of document.querySelectorAll('[data-sys]'))
  confirmTwice(b, () => post('/system', { action: b.dataset.sys }, () => toast(DONE[b.dataset.sys])));

/* ---------- réseau, nom et NAS (lsb-config.py) ---------- */

const AP = location.hostname === '10.42.0.1';      // sur LSB-Setup : première installation
let conf = null, seen = null, nasFilled = false, joining = false;
const cfg = body => call('/config', body).then(renderConfig);
const ask = body => cfg(body).then(() => true).catch(e => { toast(e.message); return false; });

const JOBS = { wifi: 'Connexion au réseau Wi-Fi…', ip: 'Changement d\'adresse…', radio: 'Wi-Fi…', band: 'Changement de bande Wi-Fi…', nas: 'Essai du NAS…', fin: 'Un instant…' };
function renderJob(j) {
  const waits = j.confirm;
  $('job').hidden = !j.running && !waits;
  $('job-row').hidden = !waits;
  $('job-msg').textContent = waits
    ? `${waits.msg}. Tu vois cette page : garder ce réglage ? Sans réponse, il est annulé dans ${waits.left} s.`
    : JOBS[j.running] || '';
  const n = j.result ? j.result.n : 0;
  if (seen !== null && n !== seen && j.result) {
    toast(j.result.msg);
    if (AP && joining && j.result.ok) joined(conf.wlan0.address);
    joining = false;
  }
  if (n !== seen) nasFilled = false;
  seen = n;
}
/* la box a rejoint le Wi-Fi : LSB-Setup va se fermer, la page avec. Sans adresse :
   le point d'accès a disparu avant la réponse. */
function joined(ip) {
  joining = false;
  clearTimeout(timer);
  for (const x of ['first', 'job', 'all', 'back']) $(x).hidden = true;
  title('');
  $('done-msg').textContent = ip ? 'La box est connectée à ton Wi-Fi.' : 'La box a sans doute rejoint ton Wi-Fi : LSB-Setup est fermé. Si ton téléphone le retrouve dans une minute, la connexion a échoué : recommence.';
  $('done-url').textContent = `http://${ip || '<adresse de la box>'}`;
  $('done').hidden = false;
}
$('job-keep').onclick = () => ask({ op: 'keep' });
$('job-undo').onclick = () => ask({ op: 'undo' });

function renderIp() {
  if (!conf) return;
  const d = conf[$('i-dev').value], manual = $('i-method').value === 'manual';
  $('i-manual').hidden = !manual;
  $('i-go').disabled = !d.connected;
}
function fillIp() {
  if (!conf) return;
  const d = conf[$('i-dev').value];
  $('i-method').value = d.method === 'manual' ? 'manual' : 'auto';
  for (const k of ['address', 'gateway', 'dns']) $('i-' + k).value = d[k];
  renderIp();
}
$('i-dev').onchange = fillIp;
$('i-method').onchange = renderIp;
$('i-form').onsubmit = e => {
  e.preventDefault();
  const dev = $('i-dev').value, manual = $('i-method').value === 'manual';
  ask({ op: 'ip', dev, method: $('i-method').value, ...(manual ? { prefix: conf[dev].prefix,
    address: $('i-address').value.trim(), gateway: $('i-gateway').value.trim(), dns: $('i-dns').value.trim() } : {}) });
};

function renderConfig(c) {
  if (!c.wlan0) return;
  const before = conf;
  conf = c;
  const w = c.wlan0, ip = JSON.stringify([c.wlan0, c.eth0].map(d => [d.address, d.method, d.gateway, d.dns]));
  $('w-now').textContent = !w.enabled ? 'Coupé' : w.connected ? `Connecté à « ${w.ssid} »${w.mhz ? (w.mhz < 5000 ? ' en 2,4 GHz' : ' en 5 GHz') : ''}` : 'Non connecté';
  $('w-scan').hidden = !w.enabled;
  $('w-band-row').hidden = !w.connected || AP;
  $('w-band').disabled = !!(c.job.running || c.job.confirm);
  if (document.activeElement !== $('w-band') || c.job.running || c.job.confirm) $('w-band').value = w.band;
  if (!w.enabled) $('w-form').hidden = true;
  if (!$('w-radio').classList.contains('sure')) $('w-radio').textContent = w.enabled ? 'Couper le Wi-Fi' : 'Activer le Wi-Fi';
  list('w-known', w.known.filter(s => s !== w.ssid).map(s => ({ name: s, sub: 'réseau connu',
    run: () => ask({ op: 'forget', ssid: s }) })), null, 'Oublier');
  hint('reseau', w.connected ? `Wi-Fi « ${w.ssid} », ${w.address}` : c.eth0.connected ? `Câble, ${c.eth0.address}` : 'Non connecté', !w.connected);
  hint('musique', c.nas.mounted ? 'NAS connecté' : c.nas.share ? 'NAS pas connecté' : 'Aucun NAS', !!c.nas.share && !c.nas.mounted);
  if (!before || $('i-form').dataset.ip !== ip) { $('i-form').dataset.ip = ip; fillIp(); }
  $('n-now').textContent = c.nas.mounted ? 'Connecté' : c.nas.share ? 'Pas connecté pour l\'instant' : 'Aucun NAS';
  if (!nasFilled) {
    nasFilled = true;
    $('n-share').value = c.nas.share;
    $('n-user').value = c.nas.user;
    $('n-pass').value = '';
    $('n-pass').placeholder = c.nas.password ? 'inchangé' : '';
  }
  if (document.activeElement !== $('s-name')) $('s-name').value = c.name;
  renderJob(c.job);
}

$('w-scan').onclick = async () => {
  $('w-scan').disabled = true;
  $('w-scan').textContent = 'Recherche…';
  try {
    const { networks } = await call('/config', { op: 'scan' });
    $('w-ssid').replaceChildren(...options([...networks.map(n => [n.ssid, `${n.ssid} (${n.signal} %${n.secure ? '' : ', sans clé'})`]),
      ['', 'Autre réseau (masqué)']]));
    $('w-form').hidden = false;
    pickNet();
  } catch (e) { toast(e.message); }
  $('w-scan').disabled = false;
  $('w-scan').textContent = 'Chercher les réseaux';
};
function pickNet() {
  const ssid = $('w-ssid').value;
  $('w-other-row').hidden = ssid !== '';
  $('w-psk').placeholder = conf.wlan0.known.includes(ssid) ? 'déjà connue : laisser vide' : '';
}
$('w-ssid').onchange = pickNet;
$('w-form').onsubmit = async e => {
  e.preventDefault();
  const hidden = $('w-ssid').value === '';
  joining = true;                       // avant la demande : la réponse peut déjà dire « connectée »
  lost = 0;
  if (await ask({ op: 'wifi', ssid: hidden ? $('w-other').value : $('w-ssid').value, psk: $('w-psk').value, hidden })) {
    $('w-psk').value = '';
    $('w-form').hidden = true;
    $('job').scrollIntoView();
  } else {
    joining = false;
  }
};
$('w-band').onchange = async () => {
  const v = $('w-band').value;
  $('w-band').blur();
  if (await ask({ op: 'band', band: v })) { if (v) $('job').scrollIntoView(); else toast('Enregistré'); } else if (conf) $('w-band').value = conf.wlan0.band;
};
confirmTwice($('w-radio'), () => ask({ op: 'radio', on: !conf.wlan0.enabled }));

$('n-form').onsubmit = e => {
  e.preventDefault();
  ask({ op: 'nas', share: $('n-share').value, user: $('n-user').value, password: $('n-pass').value });
};
$('n-scan').onclick = () => call('/config', { op: 'rescan' }).then(() => toast('Analyse lancée')).catch(e => toast(e.message));
$('s-name').onchange = async () => { if (await ask({ op: 'name', name: $('s-name').value.trim() })) toast('Enregistré'); };

$('b-save').onclick = async () => {
  try {
    save(JSON.stringify(await call('/backup'), null, 1), 'application/json', `reglages-lsb-${new Date().toISOString().slice(0, 10)}.json`);
  } catch (e) { toast(e.message); }
};
$('b-load').onclick = () => $('b-file').click();
$('b-file').onchange = async () => {
  const f = $('b-file').files[0];
  $('b-file').value = '';
  if (!f) return;
  let saved;
  try { saved = JSON.parse(await f.text()); } catch (e) { return toast('Ce fichier n\'est pas une sauvegarde de la box'); }
  try {
    await call('/backup', saved);
    toast('Réglages remis');
    open();
  } catch (e) { toast(e.message); }
};

/* ---------- Système ---------- */

let sys = null;
const sysAsk = body => call('/config', body).then(d => { if (d.ssh) renderSystem(d); return true; })
  .catch(e => { toast(e.message); return false; });
const system = () => sysAsk({ op: 'system' });
const plural = n => `${n} mise${n > 1 ? 's' : ''} à jour`;

/* noms des fuseaux donnés par le navigateur ; la box vérifie */
const zones = Intl.supportedValuesOf ? Intl.supportedValuesOf('timeZone') : ['Europe/Paris', 'UTC'];
$('t-zone').append(...options(zones.map(z => [z, z.replaceAll('_', ' ')])));
$('t-zone').onchange = async () => { if (await sysAsk({ op: 'timezone', zone: $('t-zone').value })) toast('Enregistré'); };

function renderSystem(s) {
  const u = s.update, n = (u.packages || []).length, blocked = u.blocked || [], lms = (u.lms || {}).new;
  const first = !sys, wasRunning = sys && sys.update.running;
  sys = s;
  failed = s.failed;
  drawSys();
  if (![...$('t-zone').options].some(o => o.value === s.timezone)) $('t-zone').append(new Option(s.timezone));
  if (document.activeElement !== $('t-zone')) $('t-zone').value = s.timezone;
  $('t-now').textContent = new Date((s.now + s.offset * 60) * 1000).toLocaleString('fr-FR', { timeZone: 'UTC', dateStyle: 'full', timeStyle: 'short' })
    + (s.synced ? ' (à l\'heure)' : ' (pas encore synchronisée)');

  const when = u.checked ? ', vérifié le ' + new Date(u.checked * 1000).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' }) : '';
  $('u-now').textContent = u.running ? { check: 'Recherche…', install: 'Installation… Ne débranche pas la box.', lms: 'LMS : installation… Ne débranche pas la box, la musique s\'arrête un moment.' }[u.what]
    : u.ok === false ? u.msg : u.ok && u.what !== 'check' ? u.msg : u.checked ? (n || lms ? `${plural(n + (lms ? 1 : 0))} disponible${n + (lms ? 1 : 0) > 1 ? 's' : ''}` : 'Tout est à jour') + when : 'Pas encore cherché depuis le démarrage';
  $('u-bar').hidden = !u.running;
  $('u-bar').value = u.pct || 0;
  $('u-check').disabled = u.running;
  $('u-install').hidden = !n || u.running || blocked.length > 0;
  if (!$('u-install').classList.contains('sure')) $('u-install').textContent = 'Installer ' + plural(n);
  $('u-lms').hidden = !lms || u.running;
  if (!$('u-lms').classList.contains('sure')) $('u-lms').textContent = 'Installer LMS ' + lms;
  const items = [...(u.packages || []).map(p => [p.name, p.from ? `${p.from} → ${p.to}` : `nouveau, ${p.to}`]),
    ...(blocked.length ? [['Bloquées', 'Elles toucheraient au noyau de la box : ' + blocked.join(', ')]] : [])];
  $('u-list').replaceChildren(...items.map(([name, sub]) => {
    const li = document.createElement('li'), txt = document.createElement('span'), small = document.createElement('small');
    txt.textContent = name;
    small.textContent = sub;
    txt.append(small);
    li.append(txt);
    return li;
  }));
  if (wasRunning && !u.running) toast(u.msg);

  if (first || document.activeElement !== $('ssh-mode') && !$('ssh-admin').value) $('ssh-mode').value = s.ssh.mode;
  list('ssh-keys', s.ssh.keys.map(k => ({ name: k.name === 'no comment' ? 'Clé sans nom' : k.name, id: k.id, sub: k.id.slice(0, 20) + '…',
    run: () => sysAsk({ op: 'ssh_del', id: k.id }) })), 'Aucune clé enregistrée', 'Retirer');
  hint('systeme', u.running ? 'Mise à jour en cours' : failed.length ? 'Un service est en panne' : u.reboot && u.what === 'install' ? 'Redémarrage conseillé'
    : n || lms ? `${plural(n + (lms ? 1 : 0))} disponible${n + (lms ? 1 : 0) > 1 ? 's' : ''}` : 'Mises à jour, heure, accès SSH', failed.length > 0);
}
$('u-check').onclick = () => sysAsk({ op: 'update', what: 'check' });
confirmTwice($('u-install'), () => sysAsk({ op: 'update', what: 'install' }));
confirmTwice($('u-lms'), () => sysAsk({ op: 'update', what: 'lms' }));

$('root-form').onsubmit = async e => {
  e.preventDefault();
  if (await sysAsk({ op: 'root', password: $('root-new').value, admin: $('root-admin').value })) {
    $('root-new').value = $('root-admin').value = '';
    toast('Mot de passe root changé');
  }
};
$('ssh-form').onsubmit = async e => {
  e.preventDefault();
  const admin = $('ssh-admin').value;
  $('ssh-admin').value = '';
  if (await sysAsk({ op: 'ssh', mode: $('ssh-mode').value, admin })) toast('Enregistré');
  else system();
};
$('key-form').onsubmit = async e => {
  e.preventDefault();
  if (await sysAsk({ op: 'ssh_add', key: $('key-new').value, admin: $('key-admin').value })) {
    $('key-new').value = $('key-admin').value = '';
    toast('Clé ajoutée');
  }
};
function save(txt, type, name) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([txt], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}
$('j-get').onclick = async () => {
  try {
    save((await call('/config', { op: 'journal' })).text, 'text/plain', `journal-lsb-${new Date().toISOString().slice(0, 10)}.txt`);
  } catch (e) { toast(e.message); }
};

/* ---------- relevés ---------- */

let turn = 1, lost = 0;
async function poll() {
  clearTimeout(timer);
  // page oubliée : plus de relevés, la session se ferme seule côté box
  if (document.hidden || $('all').hidden || Date.now() - lastTouch > AWAY_MS) return;
  if (!busy) {
    busy = true;
    const jobs = [['/bt', renderBt], ['/clients', renderClients], ['/system', renderSys]];
    // réseau et NAS : long à lire pour la box, sauf pendant un changement
    if (turn++ % 4 === 0 || !$('job').hidden) jobs.push(['/config', renderConfig]);
    await Promise.all(jobs.map(([p, fn]) => call(p).then(d => { lost = 0; fn(d); }).catch(e => {
      if (e.message === 'Box injoignable') lost++;
    })));
    if (sys && (sys.update.running || (turn % 6 === 0 && location.hash === '#systeme'))) await system();
    if (AP && joining && lost > 12) joined('');
    busy = false;
  }
  if (token) timer = setTimeout(poll, POLL_MS);
}
function touched() {
  const away = Date.now() - lastTouch > AWAY_MS;
  lastTouch = Date.now();
  if (away) poll();
}
for (const ev of ['pointerdown', 'keydown']) addEventListener(ev, touched);
document.addEventListener('visibilitychange', poll);

async function open() {
  try {
    renderSettings(await call('/settings'));
  } catch (e) {
    if (token) askLogin(e.message);
    return;
  }
  const [amp] = await Promise.all([call('/audio').catch(() => null), cfg().catch(e => toast(e.message))]);
  if (!token) return;
  $('a-on').hidden = !amp;
  $('a-off').hidden = !!amp;
  if (amp) renderAudio(amp);
  show('all');
  if (AP && !location.hash) location.replace('#reseau');       // première installation : droit au Wi-Fi
  route();
  $('first').hidden = !AP;
  if (location.hash !== '#systeme') system();                  // pour sa tuile
  poll();
}

if (token) open(); else askLogin();
