// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Orefie
/* LOSSLESS SOUND BOX — page web des téléphones.
 *
 * Même logique que l'écran de façade (WAVESHARE/ESP32-P4-NANO/facade/main) :
 *   lms.c   choix de la sortie suivie, état de lecture, favori
 *   ui.c    accueil : pochette, textes, progression, commandes, volume ;
 *           Bluetooth affiché à la place de LMS quand il joue sur la sortie affichée
 * Tout passe par la box en HTTPS : lsb-api (X-LSB-Token) et LMS relayé (/lms/).
 * Dans Home Assistant (intégration ha-lossless-sound-box), la page est servie
 * sous /api/lsb/ui/ : HA relaie tout et ajoute lui-même son jeton.
 */
'use strict';

const TOKEN = 'lsb-token';
const HA = location.pathname.startsWith('/api/lsb/ui/');
const BASE = HA ? '/api/lsb/ui' : '';
const POLL_MS = 1000;           // LMS : comme l'écran
const BT_MS = 2500, BT_FAST_MS = 1000;
const VOL_HOLD_MS = 2500, VOL_LIVE_MS = 200, FAV_HOLD_MS = 2000, FAV_CHECK_MS = 10000;
const $ = id => document.getElementById(id);

/* ---------- accès à la box ---------- */

class Denied extends Error {}

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  const tok = HA ? null : localStorage.getItem(TOKEN);
  if (tok) headers['X-LSB-Token'] = tok;
  if (opts.body) headers['Content-Type'] = 'application/json';
  const r = await fetch(BASE + path, { ...opts, headers, cache: opts.cache || 'no-store' });
  if (r.status === 403 && !path.startsWith('/pair')) throw new Denied();
  return r;
}

async function apiJson(path, body) {
  const r = await api(path, body ? { method: 'POST', body: JSON.stringify(body) } : {});
  if (!r.ok) throw new Error(`${path} : ${r.status}`);
  return r.json();
}

async function rpc(player, cmd) {
  const d = await apiJson('/lms/jsonrpc.js', { id: 1, method: 'slim.request', params: [player, cmd] });
  if (!d.result) throw new Error('LMS : réponse vide');
  return d.result;
}

/* ---------- association ---------- */

let pairTimer = null;

function showPair(section, msg = '') {
  stopPolling();
  $('frame').hidden = true;
  $('pair').hidden = false;
  $('ask').hidden = section !== 'ask';
  $('wait').hidden = section !== 'wait';
  $('type').hidden = section !== 'type';
  $('lost').hidden = section !== 'ha';
  $('ask-msg').textContent = msg;
}

async function startPairing() {
  const name = $('name').value.trim() || 'Téléphone';
  localStorage.setItem('lsb-name', name);
  let r;
  try {
    r = await api('/pair', { method: 'POST', body: JSON.stringify({ name, facade: true }) });
  } catch (e) {
    return showPair('ask', 'Box injoignable.');
  }
  const d = await r.json().catch(() => ({}));
  if (r.status === 409) return showPair('ask', 'Une autre demande est en cours : réessaie dans un instant.');
  if (!r.ok) return showPair('ask', d.error || 'Échec.');
  if (!d.code) return typeCode(d.id, d.left);
  $('code').textContent = d.code.replace(/(\d{3})(\d{3})/, '$1 $2');
  $('left').textContent = '';
  showPair('wait');
  pollPair(d.id);
}

/* box sans écran : le code est sur la façade, à taper ici */
let typing = null;

function typeCode(id, left) {
  typing = { id, end: Date.now() + left * 1000, busy: false };
  $('digits').value = '';
  $('type-msg').textContent = '';
  showPair('type');
  $('digits').focus();
  tickCode();
}

function tickCode() {
  clearTimeout(pairTimer);
  const left = Math.ceil((typing.end - Date.now()) / 1000);
  if (left <= 0) return showPair('ask', 'Demande expirée.');
  $('type-left').textContent = `Encore ${left} s`;
  pairTimer = setTimeout(tickCode, 1000);
}

async function sendCode() {
  const el = $('digits'), t = typing;
  el.value = el.value.replace(/\D/g, '');
  if (el.value.length !== 4 || t.busy) return;
  t.busy = true;
  let d;
  try {
    d = await (await api('/pair', { method: 'POST', body: JSON.stringify({ id: t.id, code: el.value }) })).json();
  } catch (e) {
    d = {};
  }
  t.busy = false;
  if (t !== typing || $('type').hidden) return;       // annulé ou expiré entre-temps
  if (d.state === 'accepted' && d.token) {
    clearTimeout(pairTimer);
    localStorage.setItem(TOKEN, d.token);
    return startApp();
  }
  el.value = '';
  if (d.state === 'wrong' && d.tries) {
    $('type-msg').textContent = `Ce n'est pas le bon code. Encore ${d.tries} essai${d.tries > 1 ? 's' : ''}.`;
    return el.focus();
  }
  if (!d.state) { $('type-msg').textContent = 'La box n\'a pas répondu : retape le code.'; return; }
  clearTimeout(pairTimer);
  showPair('ask', d.state === 'wrong' ? 'Trop de codes faux : attends une minute.' : 'Demande expirée.');
}

function cancelCode() {
  clearTimeout(pairTimer);
  api('/pair', { method: 'POST', body: JSON.stringify({ id: typing.id, cancel: true }) }).catch(() => {});
  showPair('ask');
}

function pollPair(id) {
  clearTimeout(pairTimer);
  pairTimer = setTimeout(async () => {
    let d;
    try {
      d = await (await api('/pair?id=' + encodeURIComponent(id))).json();
    } catch (e) {
      return pollPair(id);            // coupure passagère : on insiste
    }
    if (d.state === 'pending') {
      $('left').textContent = `Encore ${d.left} s`;
      return pollPair(id);
    }
    if (d.state === 'accepted' && d.token) {
      localStorage.setItem(TOKEN, d.token);
      return startApp();
    }
    showPair('ask', d.state === 'refused' ? 'Refusé sur l\'écran.' : 'Demande expirée.');
  }, 1500);
}

function denied() {
  if (HA) return showPair('ha');         // HA propose de refaire l'association
  localStorage.removeItem(TOKEN);
  showPair('ask', 'Association retirée par la box.');
}

/* ---------- état ---------- */

const S = {
  box: '', players: [], cur: -1, playerId: '', manual: '', manualOn: false, wasPlaying: new Set(),
  st: null, lmsDown: false,
  bt: null, btShow: false, btRunning: false,
  volWant: -1, volTick: 0,
  url: '', favTitle: '', fav: false, canFav: false, favAt: 0, favTick: 0,
  cover: '', coverUrl: '', radioKey: '', radioNow: '', radioFav: '',
};
const PAGES = ['io', 'home', 'favs', 'radios', 'lib', 'settings'];   // ordre des pages, comme l'écran
const HOME = PAGES.indexOf('home');
const OUTS = ['HDMI', 'Optique', 'Jack', 'USB'];

/* ordre des sorties : celui de la télécommande */
function rank(name) {
  const i = ['HDMI', 'Optique', 'Jack'].findIndex(k => name.includes(k));
  return i < 0 ? 3 : i;
}
const shortName = n => n.startsWith('LSB ') ? n.slice(4) : n;
const hdmiIndex = () => S.players.findIndex(p => p.name.includes('HDMI'));

/* sortie du son Bluetooth, choisie par la box */
const btIndex = () => S.players.findIndex(p => S.bt && p.id === S.bt.output);

/* début d'adresse commun aux lecteurs de cette box : une autre LSB peut jouer sur le même LMS */
async function boxPrefix() {
  if (!S.box) {
    try {
      S.box = ((await apiJson('/bt')).output || '').slice(0, 15);
    } catch (e) {
      if (e instanceof Denied) throw e;   // API muette : tous les lecteurs, on réessaie au tour suivant
    }
  }
  return S.box;
}

/* lms.c, pick_player() */
async function pickPlayer() {
  const box = await boxPrefix();
  const res = await rpc('', ['players', '0', '20']);
  const list = (res.players_loop || []).filter(p => p.connected && p.playerid.startsWith(box)).map(p => ({
    id: p.playerid, name: p.name, playing: !!p.isplaying, power: !!p.power,
  }));
  list.sort((a, b) => rank(a.name) - rank(b.name));
  S.players = list;
  if (!list.length) { S.cur = -1; return false; }

  for (const p of list) {                // un lecteur qui se met à jouer reprend la main
    if (p.playing && !S.wasPlaying.has(p.id) && p.id !== S.manual) S.manual = '';
  }
  const man = list.find(p => p.id === S.manual);
  const otherOn = list.some(p => p.id !== S.manual && p.power);
  if (man && man.power) S.manualOn = true;
  else if (S.manualOn && otherOn) S.manual = '';

  let chosen = S.manual ? list.findIndex(p => p.id === S.manual) : -1;
  if (chosen < 0) {
    let best = -1;
    list.forEach((p, i) => {
      const score = (p.playing ? 4 : 0) + (p.power ? 2 : 0) + (p.id === S.playerId ? 1 : 0);
      if (score > best) { best = score; chosen = i; }
    });
  }
  S.wasPlaying = new Set(list.filter(p => p.playing).map(p => p.id));
  S.cur = chosen;
  S.playerId = list[chosen].id;
  return true;
}

/* Radio : la box choisit (pochette du morceau, sinon logo) ; k change avec le morceau. */
function coverPath(tr) {
  if (+tr.remote) {
    return `/radio/cover?px=640&player=${S.playerId}&k=${encodeURIComponent(`${tr.artwork_url || ''} ${tr.url || ''}`)}`;
  }
  return tr.coverid ? `/lms/music/${encodeURIComponent(tr.coverid)}/cover_640x640_o.jpg` : '';
}

/* lms.c, lms_poll() et fav_poll() */
async function pollLms() {
  if (!await pickPlayer()) {
    S.st = null;
    return;
  }
  const res = await rpc(S.playerId, ['status', '-', '1', 'tags:alcdoITruNKx']);
  const tr = (res.playlist_loop || [])[0] || null;
  S.st = {
    mode: res.mode || 'stop', power: !!res.power, time: +res.time || 0,
    duration: +res.duration || (tr && +tr.duration) || 0, volume: +res['mixer volume'] || 0,
    title: tr ? tr.title || '' : '', artist: tr ? tr.artist || '' : '', album: tr ? tr.album || '' : '',
    type: tr ? tr.type || '' : '', bitrate: tr ? tr.bitrate || '' : '', cover: tr ? coverPath(tr) : '',
    samplerate: tr ? +tr.samplerate || 0 : 0, samplesize: tr ? +tr.samplesize || 0 : 0,
    at: performance.now(),
  };
  const url = tr && tr.url ? tr.url : '';
  S.favTitle = (tr && tr.remote_title) || S.st.title;
  if (S.radioUrl && url === S.radioUrl) S.favTitle = S.radioName;      // flux sans nom (FIP)
  if (url !== S.url) { S.url = url; S.fav = false; S.favAt = 0; }
  if (S.st.cover !== S.radioKey) {            // nom de la radio, demandé quand elle change
    S.radioKey = S.st.cover;
    S.radioNow = S.radioFav = '';
    if (tr && +tr.remote) {
      try {
        const r = await api(`/radio/now?player=${S.playerId}`);
        if (r.ok) ({ name: S.radioNow, url: S.radioFav } = await r.json());
        S.favAt = 0;
      } catch (e) {
        S.radioKey = null;                    // nouvel essai au prochain tour
        if (e instanceof Denied) throw e;
      }
    }
  }
  // sans titre, le flux donne son nom technique (fin de son adresse) : le nom de la radio à la place
  if (S.radioNow && S.st.title && url.split('?')[0].endsWith('/' + S.st.title)) S.st.title = S.radioNow;
  S.canFav = !!url;
  if (S.canFav && performance.now() >= S.favAt) {
    S.favAt = performance.now() + FAV_CHECK_MS;
    const ex = await rpc(S.playerId, ['favorites', 'exists', S.radioFav || url]);
    if (!S.favTick || performance.now() - S.favTick >= FAV_HOLD_MS) S.fav = !!+ex.exists;
  }
}

/* ---------- affichage (ui.c) ---------- */

const ICON_NOTE = '<svg viewBox="0 0 24 24"><path d="M9 3v10.6A4 4 0 1 0 11 17V7h6V3z"/></svg>';
const ICON_BT = '<svg viewBox="0 0 24 24"><path d="M17.7 7.7 12 2h-1v7.6L6.4 5 5 6.4l5.6 5.6L5 17.6 6.4 19l4.6-4.6V22h1l5.7-5.7-4.3-4.3zM13 5.8l1.9 1.9L13 9.6zm1.9 10.5L13 18.2v-3.8z"/></svg>';
const PATH_PLAY = 'M7 4.5v15L20 12z', PATH_PAUSE = 'M6 4.5h4.5v15H6zm7.5 0H18v15h-4.5z';

function setText(id, txt) {
  const el = $(id);
  if (el.textContent !== txt) el.textContent = txt;
}

function fmtTime(s) {
  s = Math.max(0, Math.floor(s));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

function switchMsg() {
  const b = S.bt;
  if (!b) return '';
  return b.switch === 'bt' ? 'Passage au Bluetooth...' : b.switch === 'lms' ? 'Retour à LSB...' : b.notice || '';
}

/* LMS ou Bluetooth ? Comme choose_source() de ui.c */
function chooseSource() {
  const b = S.bt, bi = btIndex();
  const lmsPlaying = bi >= 0 && S.players[bi].playing;
  S.btShow = !!(bi >= 0 && bi === S.cur && b.now && b.source === 'bt' && b.switch !== 'lms' && (S.btRunning || (S.btShow && !lmsPlaying)));
}

function renderBar() {
  const out = S.cur >= 0 ? shortName(S.players[S.cur].name) : '';
  const bar = $('bar');
  bar.className = S.lmsDown ? 'err' : '';
  setText('bar', `${S.btShow ? 'Bluetooth' : S.radioNow ? `LSB · ${S.radioNow}` : 'LSB'}${out ? ' → ' + out : ''}${S.lmsDown ? '   ⟳ LMS' : ''}`);
}

async function showCover(src) {
  if (src === S.coverUrl) return;
  S.coverUrl = src;
  const box = $('cover');
  box.classList.toggle('bt', src === 'bt');
  if (!src || src === 'bt') {
    box.innerHTML = src === 'bt' ? ICON_BT : ICON_NOTE;
    return;
  }
  try {
    const r = await api(src);              // en-tête du jeton : pas de <img src> direct
    if (!r.ok) throw new Error(r.status);
    const blob = URL.createObjectURL(await r.blob());
    if (S.coverUrl !== src) return URL.revokeObjectURL(blob);
    const old = box.querySelector('img');
    if (old) URL.revokeObjectURL(old.src);
    box.innerHTML = `<img alt="" src="${blob}">`;
  } catch (e) {
    if (e instanceof Denied) return denied();
    if (S.coverUrl === src) box.innerHTML = ICON_NOTE;
  }
}

function renderFormat(fmt) {
  const msg = switchMsg();
  setText('format', msg || fmt);
  $('format').classList.toggle('msg', !!msg);
}

function renderProgress(pos, dur, idle) {
  $('progress').firstElementChild.style.width = dur > 0 ? `${Math.min(100, pos * 100 / dur)}%` : '0';
  setText('dur', dur > 0 ? fmtTime(dur) : '');
  setText('pos', idle ? '' : fmtTime(pos));
}

function renderMode(playing) {
  $('playicon').setAttribute('d', playing ? PATH_PAUSE : PATH_PLAY);
}

function renderVolume(v) {
  const vol = $('vol');
  if (performance.now() - S.volTick >= VOL_HOLD_MS || v === S.volWant) S.volWant = -1;
  if (vol.dataset.held || S.volWant >= 0) return;
  vol.value = v;
  vol.style.setProperty('--p', v + '%');
  setText('vollbl', String(v));
}

function renderFav() {
  $('queuebtn').hidden = S.btShow;
  $('fav').hidden = !S.canFav || S.btShow;
  $('fav').classList.toggle('on', S.fav);
}

/* source choisie sur la box, même si l'appareil ne joue pas encore */
const btChosen = () => !!(S.bt && S.bt.source === 'bt');

/* page Entrées / Sorties : ui_io_set() et refresh_route() de ui.c */
function renderIo() {
  const busy = switching();
  for (const b of document.querySelectorAll('.card.in')) {
    b.classList.toggle('on', btChosen() === (b.dataset.bt === '1'));
    b.disabled = busy;
  }
  const devs = (S.bt && S.bt.devices) || [];
  const conn = devs.find(d => d.connected);
  setText('bt-info', conn ? conn.name : devs.length ? 'Non connecté' : 'Appairer');
  for (const b of document.querySelectorAll('.card.out')) {
    const i = S.players.findIndex(p => p.name.includes(b.dataset.out));
    const p = S.players[i];
    const playing = p && (p.playing || (S.btRunning && i === btIndex()));
    b.querySelector('.info').textContent = !p ? (b.dataset.out === 'USB' ? 'rien de branché' : 'indisponible')
      : playing ? '▶  en lecture' : '';
    b.classList.toggle('on', i >= 0 && i === S.cur);
    b.disabled = busy || !p;
  }
  setText('io-msg', S.ioMsg || switchMsg());
}

function render() {
  chooseSource();
  renderBar();
  renderIo();
  if (G.view === 'bt') renderBtSettings();
  if (G.view === 'menu') renderMenu();
  renderFav();
  const st = S.st;
  if (S.btShow) {
    const w = S.bt.now;
    setText('title', w.title || w.device);
    setText('artist', w.artist || '');
    setText('album', [w.source || w.album, w.device].filter(Boolean).join('  -  '));
    const dev = (S.bt.devices || []).find(d => d.mac === w.mac);
    renderFormat(`Bluetooth  ${dev ? dev.codec : ''}${w.bits > 0 ? `  ${w.bits} bits` : ''}`);
    renderProgress(w.position, w.duration, !w.duration);
    renderMode(w.status === 'playing' || (!w.source && !w.title && S.btRunning));
    showCover(w.art ? `/bt/cover?px=640&k=${w.art}` : 'bt');
    if (st) renderVolume(st.volume);
    return;
  }
  if (S.lmsDown || !st) {
    setText('title', S.lmsDown ? 'LMS injoignable' : 'Aucune sortie');
    setText('artist', '');
    setText('album', '');
    renderFormat('');
    renderProgress(0, 0, true);
    renderMode(false);
    showCover('');
    return;
  }
  setText('title', st.title || 'Rien en lecture');
  setText('artist', st.artist);
  setText('album', st.album);
  let fmt = '';
  if (st.type) {
    fmt = st.type.toUpperCase();
    if (st.samplesize > 0) fmt += `  ${st.samplesize} bits`;
    if (st.samplerate > 0) fmt += `  ${st.samplerate / 1000} kHz`;
    if (st.bitrate) fmt += `  ${st.bitrate}`;
  }
  renderFormat(fmt);
  tick();
  renderMode(st.mode === 'play');
  renderVolume(st.volume);
  showCover(st.cover);
}

/* entre deux relevés, la position avance toute seule */
function tick() {
  const st = S.st;
  if (!st || S.btShow || S.lmsDown) return;
  const idle = !st.power || st.mode === 'stop' || !st.title;
  let pos = st.time;
  if (st.mode === 'play') pos += (performance.now() - st.at) / 1000;
  if (st.duration > 0) pos = Math.min(pos, st.duration);
  renderProgress(pos, st.duration, idle);
}

/* ---------- commandes ---------- */

const switching = () => !!(S.bt && S.bt.switch);

async function btAction(action) {
  try {
    S.bt = await apiJson('/bt', { action, mac: S.bt.now.mac });
  } catch (e) {
    if (e instanceof Denied) denied();
  }
}

async function lmsCmd(cmd) {
  if (!S.playerId) return;
  try {
    await rpc(S.playerId, cmd);
  } catch (e) {
    if (e instanceof Denied) return denied();
  }
  setTimeout(refreshLms, 150);
}

function onPlay() {
  if (switching()) return;
  if (S.btShow) {
    const playing = S.bt.now.status === 'playing';
    renderMode(!playing);
    return btAction(playing ? 'pause' : 'play');
  }
  if (!S.st) return;
  const playing = S.st.mode === 'play';
  S.st.mode = playing ? 'pause' : 'play';     // retour immédiat, l'état réel suit
  renderMode(!playing);
  lmsCmd([playing ? 'pause' : 'play']);
}

function onSkip(step) {
  if (switching()) return;
  if (S.btShow) return btAction(step < 0 ? 'previous' : 'next');
  lmsCmd(['playlist', 'index', step < 0 ? '-1' : '+1']);
}

function hdmiCur() {
  const hi = hdmiIndex();
  return hi >= 0 && hi === S.cur;
}

function sendVolume() {
  S.volWant = +$('vol').value;
  S.volTick = performance.now();
  lmsCmd(['mixer', 'volume', String(S.volWant)]);
}

function onVolInput() {
  const vol = $('vol');
  vol.dataset.held = '1';
  vol.style.setProperty('--p', vol.value + '%');
  setText('vollbl', vol.value);
  // HDMI : au relâchement seulement, lsb-cec règle l'ampli cran par cran
  if (!hdmiCur() && +vol.value !== S.volWant && performance.now() - S.volTick >= VOL_LIVE_MS) sendVolume();
}

function onVolChange() {
  delete $('vol').dataset.held;
  sendVolume();
}

/* sortie choisie à la main : suivie jusqu'à ce qu'une autre se mette à jouer */
function selectPlayer(i) {
  S.manual = S.players[i].id;
  S.manualOn = false;
  S.cur = i;
  S.playerId = S.manual;
  S.volWant = -1;                             // autre sortie, autre volume
}

/* plusieurs appareils connus : demander lequel, le connecté est coloré */
function pickBt(devs) {
  $('bt-pick-list').replaceChildren(...devs.map(d => {
    const b = document.createElement('button');
    b.textContent = d.name;
    b.classList.toggle('on', d.connected);
    b.onclick = () => { $('bt-pick').hidden = true; if (!(d.connected && S.btRunning)) onInput(true, d.mac); };
    return b;
  }));
  $('bt-pick').hidden = false;
}

/* on_input() de ui.c : la box fait la bascule, on affiche l'attente */
async function onInput(bt, mac = '') {
  S.ioMsg = '';
  if (!S.bt || switching()) return;
  const known = S.bt.devices || [];
  if (bt && !mac && known.length > 1) return pickBt(known);
  if (!mac && bt === btChosen() && (!bt || S.btRunning)) return;
  if (bt && !((S.bt && S.bt.devices) || []).length) {
    S.ioMsg = 'Aucun appareil appairé : Réglages → Bluetooth sur l\'écran de la box.';
    return render();
  }
  const bi = btIndex();
  if (bi >= 0 && bi !== S.cur) selectPlayer(bi);
  S.bt.switch = bt ? 'bt' : 'lms';
  S.bt.notice = '';
  render();
  try {
    S.bt = await apiJson('/bt', { action: bt ? 'use_bt' : 'use_lms', mac });
  } catch (e) {
    if (e instanceof Denied) return denied();
  }
  render();
  refreshBt();
}

/* on_output() de ui.c : la musique suit (lsb-api /output arrête les autres sorties) */
async function onOutput(name) {
  S.ioMsg = '';
  if (switching()) return;
  const i = S.players.findIndex(p => p.name.includes(name));
  if (i < 0) return;
  selectPlayer(i);
  if (S.bt) S.bt.output = S.playerId;         // le son Bluetooth suit aussi
  render();
  try {
    await apiJson('/output', { player: S.players[i].id });
  } catch (e) {
    if (e instanceof Denied) return denied();
  }
  refreshLms();
}

async function onFav() {
  if (!S.url) return;
  const on = !S.fav;
  S.fav = on;
  S.favTick = performance.now();
  renderFav();
  try {
    const url = 'url:' + S.url, title = 'title:' + S.favTitle;
    if (!S.url.startsWith('file:')) {
      // radio : par la box, qui lui rend son logo et sa place si on la remet ; adresse du
      // favori si elle est connue, car la radio peut renvoyer vers une autre
      await apiJson('/radio', { action: on ? 'add' : 'remove', url: S.radioFav || S.url, name: S.favTitle.slice(0, 120) });
    } else {
      await rpc(S.playerId, ['favorites', on ? 'add' : 'delete', url, title]);
    }
  } catch (e) {
    if (e instanceof Denied) return denied();
  }
  S.favAt = 0;                                  // état réel au prochain tour
}

/* ---------- file d'attente (ui_queue.c) ---------- */

const Q = { open: false, rows: [], cur: -1, sig: '', player: '', title: '', timer: null, seq: 0 };
const QUEUE_MAX = 200, RELOAD_MS = 500, LONG_MS = 500;

function qMsg(txt) {
  setText('q-msg', txt || '');
  $('q-msg').hidden = !txt;
}

function openQueue() {
  Q.open = true;
  Q.sig = '';
  Q.cur = -1;
  $('q-list').innerHTML = '';
  setText('q-count', '');
  $('q-clear').hidden = true;
  qMsg('Chargement...');
  $('queue').hidden = false;
  history.pushState({ queue: true }, '');      // touche Retour d'Android : ferme la file
  loadQueue();
}

function closeQueue(fromBack = false) {
  if (!Q.open) return;
  closeSheet();
  Q.open = false;
  Q.seq++;                                     // une réponse en route sera ignorée
  clearTimeout(Q.timer);
  $('queue').hidden = true;
  if (!fromBack && history.state && history.state.queue) popOwn();
}

function reloadSoon() {
  clearTimeout(Q.timer);
  Q.timer = setTimeout(loadQueue, RELOAD_MS);
}

async function loadQueue() {
  if (!Q.open || !S.playerId) return;
  const seq = ++Q.seq;
  let res;
  try {
    res = await rpc(S.playerId, ['status', '0', String(QUEUE_MAX), 'tags:ad']);
  } catch (e) {
    if (e instanceof Denied) return denied();
    if (seq === Q.seq && !Q.rows.length) qMsg('LMS injoignable');
    return;
  }
  if (seq !== Q.seq || !Q.open) return;
  const tracks = (res.playlist_loop || []).slice(0, QUEUE_MAX);
  const total = +res.playlist_tracks || 0;
  const cur = res.playlist_cur_index === undefined ? -1 : +res.playlist_cur_index;
  const sig = total + '|' + tracks.map(t => t.title).join('\u0001');
  if (sig === Q.sig) return highlight(cur);   // même file : seul le morceau en cours change
  Q.sig = sig;
  setText('q-count', total > tracks.length ? `${total} morceaux (${tracks.length} premiers affichés)`
                     : total > 0 ? `${total} morceau${total > 1 ? 'x' : ''}` : '');
  $('q-clear').hidden = total === 0;
  qMsg(tracks.length ? '' : 'La file est vide.\nLance un album, une radio ou un favori.');
  const list = $('q-list');
  list.innerHTML = '';
  Q.rows = tracks.map((t, i) => {
    const row = document.createElement('button');
    row.className = 'row';
    const d = +t.duration || 0;
    row.innerHTML = '<span class="num"></span><span class="t"></span><span class="a"></span>';
    row.querySelector('.t').textContent = t.title || '?';
    row.querySelector('.a').textContent = (t.artist || '') + (d > 0 ? `  ·  ${fmtTime(d)}` : '');
    pressable(row, () => onRow(i), () => onRowLong(i));
    list.appendChild(row);
    return row;
  });
  Q.cur = -2;
  highlight(cur, true);
}

function highlight(cur, scroll = false) {
  if (cur === Q.cur) return;
  Q.rows.forEach((r, i) => {
    r.classList.toggle('cur', i === cur);
    r.querySelector('.num').textContent = i === cur ? '▶' : String(i + 1);
  });
  Q.cur = cur;
  if (scroll && Q.rows[cur]) Q.rows[cur].scrollIntoView({ block: 'nearest' });
}

/* toucher court ou appui long ; un défilement annule */
function pressable(el, onTap, onLong) {
  let timer = null, long = false, x = 0, y = 0;
  const cancel = () => { clearTimeout(timer); timer = null; };
  el.addEventListener('pointerdown', e => {
    long = false; x = e.clientX; y = e.clientY;
    timer = setTimeout(() => { long = true; timer = null; onLong(); }, LONG_MS);
  });
  el.addEventListener('pointermove', e => {
    if (Math.abs(e.clientX - x) + Math.abs(e.clientY - y) > 12) cancel();
  });
  el.addEventListener('pointerup', cancel);
  el.addEventListener('pointercancel', cancel);
  el.addEventListener('contextmenu', e => e.preventDefault());
  el.addEventListener('click', () => { if (!long) onTap(); });
}

function onRow(i) {
  if (i !== Q.cur) lmsCmd(['playlist', 'index', String(i)]);
  closeQueue();                               // retour à la lecture en cours
}

function sheet(title, buttons, sub = '') {
  const p = $('sheet-panel');
  p.innerHTML = '<div class="t"></div>';
  p.firstChild.textContent = title;
  if (sub) {
    const k = document.createElement('div');
    k.className = 'k';
    k.textContent = sub;
    p.appendChild(k);
  }
  for (const [txt, cls, fn] of buttons) {
    const b = document.createElement('button');
    b.textContent = txt;
    if (cls) b.className = cls;
    b.onclick = e => { e.stopPropagation(); closeSheet(); if (fn) fn(); };
    p.appendChild(b);
  }
  $('sheet').hidden = false;
}

function closeSheet() { $('sheet').hidden = true; }

function onRowLong(i) {
  const title = Q.rows[i].querySelector('.t').textContent;
  const btns = [];
  if (i !== Q.cur && i !== Q.cur + 1) {
    // LMS : l'élément finit à l'index « vers »
    const to = i > Q.cur ? Q.cur + 1 : Q.cur;
    btns.push(['⏭  Jouer ensuite', '', () => queueCmd(['playlist', 'move', String(i), String(to)])]);
  }
  btns.push(['Retirer de la file', 'danger', () => queueCmd(['playlist', 'delete', String(i)])]);
  btns.push(['Annuler', 'cancel', null]);
  sheet(title, btns);
}

function queueCmd(cmd) {
  lmsCmd(cmd);
  reloadSoon();
}

function onClear() {
  sheet('Vider la file d\'attente ?', [
    ['Vider', 'danger', () => queueCmd(['playlist', 'clear'])],
    ['Annuler', 'cancel', null],
  ]);
}

/* ---------- images et messages communs ---------- */

/* image de la box dans un cadre : chargée avec le jeton, gardée par le navigateur */
async function loadImg(box, path) {
  try {
    const r = await api(path, { cache: 'default' });
    if (!r.ok) return;
    const url = URL.createObjectURL(await r.blob());
    const img = new Image();
    img.alt = '';
    img.onload = () => { box.replaceChildren(img); };
    img.src = url;
  } catch (e) {
    if (e instanceof Denied) denied();
  }
}

let toastTimer = null;
function toast(txt) {
  setText('toast', txt);
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 2500);
}

function pageMsg(id, txt) {
  setText(id, txt || '');
  $(id).hidden = !txt;
}

/* ---------- favoris (ui_fav.c) ---------- */

const F = { items: null, sig: '', seq: 0 };

/* genre affiché sous le nom, d'après l'adresse */
function favKind(f) {
  if (f.url.startsWith('db:album')) return 'Album';
  if (f.url.startsWith('db:contributor')) return 'Artiste';
  if (f.url.startsWith('file:')) return 'Morceau';
  if (f.type === 'playlist' || f.url.includes('playlist')) return 'Liste de lecture';
  return 'Flux';
}

async function loadFavs() {
  if (F.items === null) pageMsg('fav-msg', 'Chargement...');
  const seq = ++F.seq;
  let d;
  try {
    d = await apiJson('/fav');
  } catch (e) {
    if (e instanceof Denied) return denied();
    if (!F.items || !F.items.length) pageMsg('fav-msg', 'Box injoignable');
    return;
  }
  if (seq !== F.seq) return;
  const items = d.items || [];
  const sig = JSON.stringify(items);
  if (sig === F.sig) return;                  // rien de neuf : images gardées
  F.sig = sig;
  F.items = items;
  pageMsg('fav-msg', items.length ? '' :
    'Aucun favori.\nAjoute-en avec le cœur de l\'accueil,\nou depuis un album de la bibliothèque.');
  const list = $('fav-list');
  list.replaceChildren(...items.map(f => {
    const row = document.createElement('button');
    row.className = 'frow';
    row.innerHTML = `<div class="thumb">${ICON_NOTE}</div><span class="t"></span><span class="k"></span>`;
    row.querySelector('.t').textContent = f.name;
    row.querySelector('.k').textContent = favKind(f);
    if (f.image) loadImg(row.querySelector('.thumb'), `/radio/logo?u=${encodeURIComponent(f.image)}&px=240&fill=1`);
    pressable(row, () => favPlay(f, true), () => favSheet(f));
    return row;
  }));
}

/* par l'adresse, pas l'index : la liste a pu changer depuis son affichage (lms.c) */
async function favPlay(f, play) {
  if (!S.playerId) return;
  try {
    const ex = await rpc(S.playerId, ['favorites', 'exists', f.url]);
    if (ex.index === undefined) return toast('Favori introuvable');
    await rpc(S.playerId, ['favorites', 'playlist', play ? 'play' : 'add', `item_id:${ex.index}`]);
  } catch (e) {
    if (e instanceof Denied) return denied();
    return toast('Échec : box injoignable');
  }
  if (play) goto(HOME); else toast('✓  Ajouté à la file');
  setTimeout(refreshLms, 300);
}

async function favRemove(f) {
  try {
    await apiJson('/fav', { action: 'remove', url: f.url });
    toast('Retiré des favoris');
  } catch (e) {
    if (e instanceof Denied) return denied();
    toast('Échec : box injoignable');
  }
  S.favAt = 0;                                 // cœur de l'accueil à jour
  loadFavs();
}

function favSheet(f) {
  sheet(f.name, [
    ['▶  Lire', '', () => favPlay(f, true)],
    ['+  Ajouter à la file', 'second', () => favPlay(f, false)],
    ['Retirer des favoris', 'danger', () => favRemove(f)],
    ['Annuler', 'cancel', null],
  ], favKind(f));
}

/* ---------- radios (ui_radio.c) ---------- */

const R = { mine: null, sig: '', seq: 0, sseq: 0, timer: null, dirty: false };
const SEARCH_MIN = 2, SEARCH_DELAY_MS = 400;

/* écouter : l'adresse sur la sortie suivie, retour à l'accueil */
async function radioPlay(r) {
  if (!S.playerId) return;
  S.radioUrl = r.url;
  S.radioName = r.name;
  try {
    await rpc(S.playerId, ['playlist', 'play', r.url, r.name]);
  } catch (e) {
    if (e instanceof Denied) return denied();
    return toast('Échec : box injoignable');
  }
  goto(HOME);
  setTimeout(refreshLms, 300);
}

async function loadRadios() {
  if (R.mine === null) pageMsg('r-msg', 'Chargement...');
  const seq = ++R.seq;
  let d;
  try {
    d = await apiJson('/radio');
  } catch (e) {
    if (e instanceof Denied) return denied();
    if (!R.mine || !R.mine.length) pageMsg('r-msg', 'Box injoignable');
    return;
  }
  if (seq !== R.seq) return;
  const mine = d.mine || [];
  const sig = JSON.stringify(mine);
  if (sig === R.sig) return;                  // rien de neuf : logos gardés
  R.sig = sig;
  R.mine = mine;
  pageMsg('r-msg', mine.length ? '' : 'Aucune radio : cherche-en une, puis touche +');
  $('r-grid').replaceChildren(...mine.map(r => {
    const t = document.createElement('button');
    t.className = 'tile';
    t.innerHTML = `<div class="thumb">${ICON_NOTE}</div><span class="n"></span>`;
    t.querySelector('.n').textContent = r.name;
    if (r.logo) loadImg(t.querySelector('.thumb'), `/radio/logo?u=${encodeURIComponent(r.logo)}&px=256`);
    pressable(t, () => radioPlay(r), () => sheet(r.name, [
      ['▶  Écouter', '', () => radioPlay(r)],
      ['Retirer de mes radios', 'danger', () => radioMine(r, false).then(loadRadios)],
      ['Annuler', 'cancel', null],
    ]));
    return t;
  }));
}

async function radioMine(r, add) {
  R.dirty = true;
  try {
    await apiJson('/radio', add ? { action: 'add', name: r.name, url: r.url, logo: r.logo || '' }
                                : { action: 'remove', url: r.url });
    if (!add) toast('Retirée de mes radios');
    return true;
  } catch (e) {
    if (e instanceof Denied) denied();
    else toast('Échec : box injoignable');
    return false;
  }
}

function openRadioSearch() {
  $('rs-list').replaceChildren();
  $('rs-input').value = '';
  setText('rs-msg', 'Tape au moins 2 lettres');
  $('rsearch').hidden = false;
  history.pushState({ overlay: 'rsearch' }, '');
  $('rs-input').focus();
}

function closeRadioSearch(fromBack = false) {
  if ($('rsearch').hidden) return;
  clearTimeout(R.timer);
  R.sseq++;                                    // une réponse en route ne s'affichera pas
  $('rs-input').blur();
  $('rsearch').hidden = true;
  if (!fromBack && history.state && history.state.overlay === 'rsearch') popOwn();
  if (R.dirty) { R.dirty = false; loadRadios(); }   // une radio ajoutée ou retirée
}

async function radioSearch() {
  clearTimeout(R.timer);
  const q = $('rs-input').value.trim();
  const seq = ++R.sseq;
  if (q.length < SEARCH_MIN) {
    $('rs-list').replaceChildren();
    return setText('rs-msg', 'Tape au moins 2 lettres');
  }
  if (!$('rs-list').children.length) setText('rs-msg', 'Recherche...');
  let d;
  try {
    d = await apiJson('/radio/search?q=' + encodeURIComponent(q));
  } catch (e) {
    if (e instanceof Denied) return denied();
    if (seq === R.sseq) { $('rs-list').replaceChildren(); setText('rs-msg', 'Annuaire injoignable'); }
    return;
  }
  if (seq !== R.sseq) return;
  const res = d.results || [];
  setText('rs-msg', res.length ? '' : 'Aucune radio trouvée');
  $('rs-list').replaceChildren(...res.map(r => {
    const row = document.createElement('div');
    row.className = 'rrow';
    row.setAttribute('role', 'button');
    row.innerHTML = `<div class="thumb">${ICON_NOTE}</div><span class="t"></span><span class="i"></span>` +
                    '<button class="add"></button>';
    row.querySelector('.t').textContent = r.name;
    row.querySelector('.i').textContent = r.info || '';
    const add = row.querySelector('.add');
    const showAdd = () => { add.textContent = r.mine ? '✓' : '+'; add.classList.toggle('mine', !!r.mine); };
    showAdd();
    add.onclick = async e => {
      e.stopPropagation();
      r.mine = !r.mine;
      showAdd();
      if (!await radioMine(r, r.mine)) { r.mine = !r.mine; showAdd(); }
    };
    row.onclick = () => { closeRadioSearch(); radioPlay(r); };
    if (r.logo) loadImg(row.querySelector('.thumb'), `/radio/logo?u=${encodeURIComponent(r.logo)}&px=144`);
    return row;
  }));
}

/* ---------- bibliothèque (ui_lib.c, lib.c) ---------- */

const L = { view: 'home', backTo: 'home', genresOk: false, seq: 0, sseq: 0, timer: null, artist: '' };
const LIB_MAX_ITEMS = 250, LIB_MAX_ALBUMS = 60, LIB_SEARCH_DELAY_MS = 300;

function libView(v) {
  L.view = v;
  for (const k of ['home', 'list', 'albums']) $('lv-' + k).hidden = k !== v;
  if (v === 'home') loadGenres();
}

/* une vue plus loin : la touche Retour d'Android y revient */
function libEnter(v) {
  libView(v);
  history.pushState({ lib: v }, '');
}

function libBack() {
  if (history.state && history.state.lib) history.back();      // popstate fait le reste
  else libGoBack();
}

function libGoBack() {
  L.seq++;                                     // plus de réponse à afficher
  libView(L.view === 'albums' ? L.backTo : 'home');
}

async function loadGenres() {
  if (L.genresOk) return;
  pageMsg('l-home-msg', 'Chargement...');
  let res;
  try {
    res = await rpc('', ['genres', '0', String(LIB_MAX_ITEMS)]);
  } catch (e) {
    if (e instanceof Denied) return denied();
    return pageMsg('l-home-msg', 'LMS injoignable');
  }
  const g = res.genres_loop || [];
  pageMsg('l-home-msg', g.length ? '' : 'Aucun genre');
  $('l-genres').replaceChildren(...g.map(it => {
    const b = document.createElement('button');
    b.textContent = it.genre;
    b.onclick = () => openGenre(it.id, it.genre);
    return b;
  }));
  L.genresOk = g.length > 0;
}

/* artistes (d'un genre ou d'une recherche) dans une liste */
function artistRows(list, res, onPick) {
  const items = (res.artists_loop || []).slice(0, LIB_MAX_ITEMS);
  const rows = items.map(it => {
    const b = document.createElement('button');
    b.className = 'arow';
    b.textContent = it.artist;
    b.onclick = () => onPick(it.id, it.artist);
    return b;
  });
  const total = +res.count || 0;
  if (total > items.length) {
    const m = document.createElement('div');
    m.className = 'more';
    m.textContent = `... et ${total - items.length} autres`;
    rows.push(m);
  }
  list.replaceChildren(...rows);
  return items.length;
}

async function openGenre(id, name) {
  setText('l-list-title', name);
  $('l-list').replaceChildren();
  pageMsg('l-list-msg', 'Chargement...');
  libEnter('list');
  const seq = ++L.seq;
  let res;
  try {
    res = await rpc('', ['artists', '0', String(LIB_MAX_ITEMS), `genre_id:${id}`]);
  } catch (e) {
    if (e instanceof Denied) return denied();
    if (seq === L.seq) pageMsg('l-list-msg', 'LMS injoignable');
    return;
  }
  if (seq !== L.seq) return;
  const n = artistRows($('l-list'), res, (aid, aname) => openAlbums(aid, aname, 'list'));
  pageMsg('l-list-msg', n ? '' : 'Aucun artiste trouvé');
  $('l-list').scrollTop = 0;
}

async function openAlbums(id, name, from) {
  L.artist = name;
  L.backTo = from;
  setText('l-alb-title', name);
  $('l-grid').replaceChildren();
  $('l-grid').scrollTop = 0;
  pageMsg('l-alb-msg', 'Chargement...');
  libEnter('albums');
  const seq = ++L.seq;
  let res;
  try {
    res = await rpc('', ['albums', '0', String(LIB_MAX_ALBUMS), `artist_id:${id}`, 'tags:lyja', 'sort:yearalbum']);
  } catch (e) {
    if (e instanceof Denied) return denied();
    if (seq === L.seq) pageMsg('l-alb-msg', 'LMS injoignable');
    return;
  }
  if (seq !== L.seq) return;
  const albums = (res.albums_loop || []).slice(0, LIB_MAX_ALBUMS);
  pageMsg('l-alb-msg', albums.length ? '' : 'Aucun album');
  $('l-grid').replaceChildren(...albums.map(a => {
    const c = document.createElement('button');
    c.className = 'album';
    c.innerHTML = `<div class="thumb">${ICON_NOTE}</div><span class="t"></span><span class="y"></span>`;
    c.querySelector('.t').textContent = a.album;
    if (+a.year > 0) c.querySelector('.y').textContent = a.year;
    if (a.artwork_track_id) {
      loadImg(c.querySelector('.thumb'), `/lms/music/${encodeURIComponent(a.artwork_track_id)}/cover_300x300_o.jpg`);
    }
    c.onclick = () => albumSheet(a);
    return c;
  }));
}

async function albumCmd(a, play) {
  if (!S.playerId) return;
  try {
    await rpc(S.playerId, ['playlistcontrol', `cmd:${play ? 'load' : 'add'}`, `album_id:${a.id}`]);
  } catch (e) {
    if (e instanceof Denied) return denied();
    return toast('Échec : box injoignable');
  }
  if (play) goto(HOME); else toast('✓  Ajouté à la file');
  setTimeout(refreshLms, 300);
}

async function albumFav(a) {
  try {
    await apiJson('/fav', { action: 'add', name: a.album, url: a.favorites_url,
                            image: a.artwork_track_id ? `music/${a.artwork_track_id}/cover` : '' });
    toast('✓  Ajouté aux favoris');
  } catch (e) {
    if (e instanceof Denied) return denied();
    toast('Échec : box injoignable');
  }
  S.favAt = 0;
}

function albumSheet(a) {
  const btns = [['▶  Lire l\'album', '', () => albumCmd(a, true)],
                ['+  Ajouter à la file', 'second', () => albumCmd(a, false)]];
  if (a.favorites_url) btns.push(['✓  Ajouter aux favoris', 'second', () => albumFav(a)]);
  btns.push(['Annuler', 'cancel', null]);
  sheet(a.album, btns, +a.year > 0 ? `${L.artist}  ·  ${a.year}` : L.artist);
}

function openLibSearch() {
  $('ls-list').replaceChildren();
  $('ls-input').value = '';
  setText('ls-msg', 'Tape au moins 2 lettres');
  $('lsearch').hidden = false;
  history.pushState({ overlay: 'lsearch' }, '');
  $('ls-input').focus();
}

function closeLibSearch(fromBack = false, after = null) {
  if ($('lsearch').hidden) return;
  clearTimeout(L.timer);
  L.sseq++;
  $('ls-input').blur();
  $('lsearch').hidden = true;
  if (!fromBack && history.state && history.state.overlay === 'lsearch') popOwn(after);
  else if (after) after();
}

async function libSearch() {
  clearTimeout(L.timer);
  const q = $('ls-input').value.trim();
  const seq = ++L.sseq;
  if (q.length < SEARCH_MIN) {
    $('ls-list').replaceChildren();
    return setText('ls-msg', 'Tape au moins 2 lettres');
  }
  if (!$('ls-list').children.length) setText('ls-msg', 'Recherche...');
  let res;
  try {
    res = await rpc('', ['artists', '0', String(LIB_MAX_ITEMS), `search:${q}`]);
  } catch (e) {
    if (e instanceof Denied) return denied();
    if (seq === L.sseq) { $('ls-list').replaceChildren(); setText('ls-msg', 'LMS injoignable'); }
    return;
  }
  if (seq !== L.sseq) return;
  // albums ouverts une fois la recherche retirée de l'historique : la vue garde son entrée
  const n = artistRows($('ls-list'), res, (id, name) => closeLibSearch(false, () => openAlbums(id, name, 'home')));
  setText('ls-msg', n ? '' : 'Aucun artiste trouvé');
}

/* ---------- réglages (ui_settings.c et sous-pages) ---------- */

const G = { view: 'menu', timer: null, armed: null, armTimer: null, sent: null, gone: false,
            maxHeld: false, audio: null };
const DELAYS = [5, 15, 30, 60, 0], CONFIRM_MS = 5000, SET_POLL_MS = 1000;

function setView(v) {
  G.view = v;
  for (const k of ['menu', 'bt', 'audio', 'phone', 'sys']) $('sv-' + k).hidden = k !== v;
  disarm();
  clearTimeout(G.timer);
  if (v === 'audio') pollAudio();
  if (v === 'sys') pollSys();
  if (v === 'bt') { renderBtSettings(); refreshBt(); }
  if (v === 'phone') setText('ph-name', localStorage.getItem('lsb-name') || 'Téléphone');
  if (v === 'menu') renderMenu();
}

function setEnter(v) {
  setView(v);
  history.pushState({ set: v }, '');
}

function setBack() {
  if (history.state && history.state.set) history.back();      // popstate fait le reste
  else setView('menu');
}

/* ligne d'état de chaque rubrique du menu */
function renderMenu() {
  const b = S.bt, devs = (b && b.devices) || [];
  const d = devs.find(x => x.connected);
  setText('ms-bt', !b ? 'Box injoignable' : b.pairing > 0 ? 'Appairage ouvert'
          : d ? d.name + (d.codec ? ', ' + d.codec : '') : 'Aucun appareil connecté');
  $('ms-bt').classList.toggle('ok', !!d);
  setText('ms-audio', 'Volume maximum, veille de l\'ampli');
  setText('ms-phone', localStorage.getItem('lsb-name') || 'Téléphone');
  setText('ms-sys', 'État de la box, redémarrer, éteindre');
}

/* confirmation par un deuxième appui (« Oublier », « Redémarrer »...) */
function arm(btn, text, onConfirm, hintId, hintTxt) {
  if (G.armed && G.armed.btn === btn) {
    const fn = G.armed.fn;
    disarm();
    return fn();
  }
  disarm();
  G.armed = { btn, text: btn.textContent, fn: onConfirm, hintId };
  btn.textContent = text;
  btn.classList.add('arm');
  if (hintId) { setText(hintId, hintTxt); $(hintId).className = 'hint strong'; }
  G.armTimer = setTimeout(disarm, CONFIRM_MS);
}

function disarm() {
  clearTimeout(G.armTimer);
  const a = G.armed;
  if (!a) return;
  G.armed = null;
  a.btn.textContent = a.text;
  a.btn.classList.remove('arm');
  if (a.hintId) { setText(a.hintId, ''); $(a.hintId).className = 'hint'; }
}

/* --- Bluetooth (ui_bt.c) --- */

let btSig = '';
function renderBtSettings() {
  if (G.view !== 'bt') return;
  const b = S.bt, pair = $('bt-pair'), hint = $('bt-hint');
  if (!b) {
    hint.className = 'hint err';
    setText('bt-hint', 'Box injoignable');
    pair.disabled = true;
    return;
  }
  pair.disabled = false;
  hint.className = 'hint';
  if (b.pairing > 0) {
    pair.textContent = `Appairage ouvert  ${Math.floor(b.pairing / 60)}:${String(b.pairing % 60).padStart(2, '0')}  -  Annuler`;
    pair.classList.add('ok');
    setText('bt-hint', 'Dans les réglages Bluetooth du téléphone ou de l\'Echo, choisis LOSSLESS BOX.');
  } else {
    pair.textContent = 'Appairer un appareil';
    pair.classList.remove('ok');
    setText('bt-hint', 'Pour écouter un appareil déjà connu : Entrées / Sorties, puis Bluetooth.');
  }
  const devs = b.devices || [];
  const sig = JSON.stringify(devs);
  if (sig === btSig) return;                  // liste reconstruite seulement si elle change
  btSig = sig;
  if (G.armed && G.armed.btn.closest('#bt-list')) disarm();
  if (!devs.length) {
    const m = document.createElement('div');
    m.className = 'more';
    m.textContent = 'Aucun appareil connu';
    return $('bt-list').replaceChildren(m);
  }
  $('bt-list').replaceChildren(...devs.map(d => {
    const c = document.createElement('div');
    c.className = 'dcard';
    c.innerHTML = '<span class="t"></span><span class="s"></span>';
    c.querySelector('.t').textContent = d.name;
    const s = c.querySelector('.s');
    s.textContent = (!d.connected ? 'Non connecté' : d.playing ? 'En lecture' : 'Connecté') +
                    (d.connected && d.codec ? '  -  ' + d.codec : '');
    s.classList.toggle('ok', d.connected);
    if (d.connected) {
      const dis = document.createElement('button');
      dis.textContent = 'Déconnecter';
      dis.style.left = '18px';
      dis.onclick = () => { disarm(); dis.disabled = true; btSettingsAction('disconnect', d.mac); };
      c.appendChild(dis);
    }
    const f = document.createElement('button');
    f.textContent = 'Oublier';
    f.style.right = '18px';
    f.onclick = () => arm(f, 'Confirmer ?', () => { f.disabled = true; btSettingsAction('forget', d.mac); });
    c.appendChild(f);
    return c;
  }));
}

async function btSettingsAction(action, mac = '') {
  try {
    S.bt = await apiJson('/bt', { action, mac });
  } catch (e) {
    if (e instanceof Denied) return denied();
    $('bt-hint').className = 'hint err';
    setText('bt-hint', 'La box n\'a pas pu faire cette action');
  }
  btSig = '';                                  // redessiner à la réponse
  render();
}

/* --- Audio (ui_audio.c) --- */

function audioEnable(on) {
  $('au-max').disabled = !on;
  $('au-wake').disabled = !on;
  for (const b of $('au-delays').children) b.disabled = !on;
}

function renderAudio(st, err) {
  const hint = $('au-hint');
  if (err) {
    audioEnable(false);
    hint.className = 'hint err';
    return setText('au-hint', err);
  }
  audioEnable(true);
  hint.className = 'hint';
  setText('au-hint', 'Le curseur de volume ne dépassera jamais le maximum. Les boutons de l\'ampli, eux, ne sont pas limités.');
  setText('au-level', !st.amp_on ? 'Ampli éteint' : st.level === null ? 'Niveau actuel inconnu'
                                                   : `Niveau actuel : ${st.level} dB`);
  if (!G.maxHeld) {
    $('au-max').value = st.vol_max;
    showMax();
  }
  [...$('au-delays').children].forEach((b, i) => b.classList.toggle('on', DELAYS[i] === st.standby_min));
  $('au-wake').classList.toggle('on', !!st.wake);
}

function showMax() {
  const s = $('au-max');
  setText('au-max-val', `${s.value} dB`);
  s.style.setProperty('--p', ((s.value - s.min) * 100 / (s.max - s.min)) + '%');
}

async function audioSet(body) {
  let st = null, err = '';
  try {
    const r = await api('/audio', body ? { method: 'POST', body: JSON.stringify(body) } : {});
    if (r.ok) st = await r.json();
    else err = r.status === 500 ? 'Commande de l\'ampli indisponible (lsb-cec)' : 'La box a refusé ce réglage';
  } catch (e) {
    if (e instanceof Denied) return denied();
    err = 'Box injoignable';
  }
  if (G.view === 'audio') renderAudio(st, err);
}

async function pollAudio() {
  clearTimeout(G.timer);
  await audioSet(null);
  if (G.view === 'audio' && running) G.timer = setTimeout(pollAudio, SET_POLL_MS);
}

/* --- Ce téléphone --- */

function forgetPhone() {
  localStorage.removeItem(TOKEN);
  showPair('ask', 'Association oubliée sur ce téléphone. Elle reste dans la liste de l\'écran tant qu\'elle n\'y est pas retirée.');
}

/* --- Système (ui_system.c) --- */

function sysRow(k, txt, bad = false) {
  setText('sys-' + k, txt === null || txt === '' ? '--' : txt);
  $('sys-' + k).classList.toggle('err', bad);
}

function sysHint(txt, cls = '') {
  setText('sys-hint', txt);
  $('sys-hint').className = 'hint ' + cls;
}

function sysEnable(on) {
  $('sys-reboot').disabled = !on;
  $('sys-off').disabled = !on;
}

async function pollSys() {
  clearTimeout(G.timer);
  let st = null, down = false, err = '';
  try {
    const r = await api('/system');
    if (r.ok) st = await r.json(); else err = 'La box a refusé cette action';
  } catch (e) {
    if (e instanceof Denied) return denied();
    down = true;
  }
  if (G.view !== 'sys') return;
  if (!st) {
    if (G.sent && down) {
      G.gone = true;
      if (G.sent === 'poweroff') sysHint('Box éteinte. Pour la rallumer, débranche puis rebranche son alimentation.', 'strong');
    } else {
      G.sent = null;
      sysEnable(!down);
      sysHint(down ? 'Box injoignable' : err, 'err');
    }
  } else if (G.sent && !G.gone) {
    // elle répond encore : arrêt en cours
  } else {
    G.sent = null;
    sysEnable(true);
    if (!G.armed) sysHint('');
    sysRow('temp', st.temp ? `${st.temp} °C` : null, st.temp >= 80);
    const m = Math.floor((st.uptime || 0) / 60);
    sysRow('up', m >= 1440 ? `${Math.floor(m / 1440)} j ${Math.floor(m % 1440 / 60)} h`
               : m >= 60 ? `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, '0')}` : `${m} min`);
    sysRow('mem', st.mem_total ? `${st.mem_used} sur ${st.mem_total} Mo` : null);
    const go = v => (v / 1024).toFixed(1).replace('.', ',');
    sysRow('disk', st.disk_total ? `${go(st.disk_free)} sur ${go(st.disk_total)} Go` : null, st.disk_free < 1024);
    sysRow('wifi', st.wifi < 0 ? `${st.wifi} dBm` : null);
    sysRow('lms', st.lms || 'ne répond pas', !st.lms);
    sysRow('os', st.os);
    sysRow('kernel', st.kernel);
  }
  if (G.view === 'sys' && running) G.timer = setTimeout(pollSys, SET_POLL_MS);
}

function onSysAction(btn) {
  const act = btn.dataset.act;
  arm(btn, act === 'poweroff' ? 'Éteindre ?' : 'Redémarrer ?', async () => {
    sysEnable(false);
    G.sent = act;
    G.gone = false;
    sysHint(act === 'poweroff' ? 'Extinction de la box...' : 'Redémarrage de la box, environ une minute...', 'acc');
    try {
      await apiJson('/system', { action: act });
    } catch (e) {
      if (e instanceof Denied) return denied();
    }
  }, 'sys-hint', act === 'poweroff'
    ? 'Appuie encore pour confirmer. Pour la rallumer, il faudra débrancher puis rebrancher la box.'
    : 'Appuie encore pour confirmer. La musique va s\'arrêter.');
}

/* page affichée : sa liste est relue (ui_*_set_visible) */
function pageShown(name) {
  if (name === 'settings') setView('menu');           // on retrouve toujours le menu
  if (name === 'favs') loadFavs();
  if (name === 'radios') loadRadios();
  if (name === 'lib' && L.view === 'home') loadGenres();
}

/* à chaque relevé : autre sortie ou morceau suivant -> file relue */
function queueFollow() {
  const title = S.st ? S.st.title : '';
  if (S.playerId === Q.player && title === Q.title) return;
  Q.player = S.playerId;
  Q.title = title;
  if (Q.open) reloadSoon();
}

/* ---------- relevés ---------- */

let lmsTimer = null, btTimer = null, tickTimer = null, running = false;

async function refreshLms() {
  clearTimeout(lmsTimer);
  try {
    await pollLms();
    S.lmsDown = false;
  } catch (e) {
    if (e instanceof Denied) return denied();
    S.lmsDown = true;
  }
  render();
  queueFollow();
  if (running) lmsTimer = setTimeout(refreshLms, POLL_MS);
}

async function refreshBt() {
  clearTimeout(btTimer);
  try {
    const was = S.bt && S.bt.output, ran = S.btRunning;
    S.bt = await apiJson('/bt');
    S.btRunning = (S.bt.devices || []).some(d => d.playing);
    // le Bluetooth démarre (LMS muet) ou change de sortie : montrer la sienne
    const bi = btIndex();
    if (bi >= 0 && bi !== S.cur && S.btRunning && !S.players.some(p => p.playing) && (!ran || was !== S.bt.output)) selectPlayer(bi);
  } catch (e) {
    if (e instanceof Denied) return denied();
  }
  render();
  const fast = (S.bt && S.bt.now && S.bt.now.status === 'playing') || switching()
               || (PAGES[curPage] === 'settings' && G.view === 'bt');
  if (running) btTimer = setTimeout(refreshBt, fast ? BT_FAST_MS : BT_MS);
}

function startPolling() {
  if (running) return;
  running = true;
  refreshLms();
  refreshBt();
  tickTimer = setInterval(tick, 250);
  if (G.view === 'audio') pollAudio();
  if (G.view === 'sys') pollSys();
}

function stopPolling() {
  running = false;
  clearTimeout(lmsTimer);
  clearTimeout(btTimer);
  clearInterval(tickTimer);
}

/* ---------- pages ---------- */

// page de départ : l'accueil, ou celle nommée après # (https://box/#io)
let curPage = PAGES.includes(location.hash.slice(1)) ? PAGES.indexOf(location.hash.slice(1)) : HOME;

function goto(i, smooth = true) {
  const p = $('pages');
  p.scrollTo({ left: i * 720, behavior: smooth ? 'smooth' : 'instant' });
}

function onScroll() {
  const i = Math.round($('pages').scrollLeft / 720);
  if (i === curPage) return;
  if (PAGES[curPage] === 'settings') setView('menu');   // Réglages quittés : retour au menu
  curPage = i;
  S.ioMsg = '';
  pageShown(PAGES[i]);
  $('dots').querySelectorAll('span').forEach((d, k) => d.classList.toggle('on', k === i));
}

/* ---------- mise en place ---------- */

/* l'écran (720 x 1280) le plus grand possible dans la fenêtre, centré : la
   résolution et le format du téléphone (et la barre de Chrome) sont lus ici */
let fitW = 0, fitH = 0;
function fit() {
  const f = $('frame'), w = f.clientWidth;
  // le clavier d'Android réduit la hauteur : la page ne doit pas rapetisser pour autant
  if (w !== fitW) { fitW = w; fitH = 0; }
  fitH = Math.max(fitH, f.clientHeight);
  const h = fitH;
  if (!w || !h) return;
  const s = Math.min(w / 720, h / 1280);
  const x = (w - 720 * s) / 2, y = (h - 1280 * s) / 2;
  $('stage').style.transform = `translate(${x}px, ${y}px) scale(${s})`;
}

function startApp() {
  clearTimeout(pairTimer);
  $('pair').hidden = true;
  $('frame').hidden = false;
  fit();
  goto(curPage, false);
  pageShown(PAGES[curPage]);
  startPolling();
}

$('name').value = localStorage.getItem('lsb-name') || '';
$('go').onclick = startPairing;
$('digits').oninput = sendCode;
$('type-cancel').onclick = cancelCode;
$('cancel').onclick = () => { clearTimeout(pairTimer); showPair('ask'); };
$('play').onclick = onPlay;
$('prev').onclick = () => onSkip(-1);
$('next').onclick = () => onSkip(1);
$('fav').onclick = onFav;
$('queuebtn').onclick = openQueue;
$('q-back').onclick = () => closeQueue();
$('q-clear').onclick = onClear;
$('sheet').onclick = closeSheet;               // toucher le voile : fermer
$('sheet-panel').onclick = e => e.stopPropagation();
/* retour dans l'historique demandé par la page elle-même (bouton ‹ d'un calque) :
   pas un « Retour » de plus ; after : à faire une fois l'historique à jour */
let ownPop = null;
function popOwn(after = null) {
  ownPop = after || (() => {});
  history.back();
}

/* touche Retour d'Android : ferme ce qui est ouvert, ou remonte d'une vue */
window.addEventListener('popstate', () => {
  if (ownPop) {
    const fn = ownPop;
    ownPop = null;
    return fn();
  }
  if (!$('sheet').hidden) closeSheet();
  if (Q.open) return closeQueue(true);
  if (!$('rsearch').hidden) return closeRadioSearch(true);
  if (!$('lsearch').hidden) return closeLibSearch(true);
  // une vue plus loin : celle de la page affichée remonte
  if (PAGES[curPage] === 'settings' && G.view !== 'menu') return setView('menu');
  if (L.view !== 'home') libGoBack();
});
$('l-open').onclick = openLibSearch;
for (const b of document.querySelectorAll('.mitem[data-v]')) b.onclick = () => setEnter(b.dataset.v);
$('to-admin').onclick = () => { location.href = '/parametres.html'; };
$('to-admin').hidden = HA;                      // mot de passe de la box : pas à travers Home Assistant
for (const b of document.querySelectorAll('.sback')) b.onclick = setBack;
$('bt-pair').onclick = () => { disarm(); $('bt-pair').disabled = true;
                               btSettingsAction(S.bt && S.bt.pairing > 0 ? 'pair_stop' : 'pair'); };
$('au-delays').innerHTML = DELAYS.map(d => `<button>${d ? d + ' min' : 'Jamais'}</button>`).join('');
[...$('au-delays').children].forEach((b, i) => { b.onclick = () => audioSet({ standby_min: DELAYS[i] }); });
$('au-max').addEventListener('input', () => { G.maxHeld = true; showMax(); });
$('au-max').addEventListener('change', () => { G.maxHeld = false; audioSet({ vol_max: +$('au-max').value }); });
$('au-wake').onclick = () => audioSet({ wake: !$('au-wake').classList.contains('on') });
$('ph-forget').onclick = () => arm($('ph-forget'), 'Confirmer : oublier ?', forgetPhone, 'ph-hint',
  'Appuie encore pour confirmer. Il faudra réassocier ce téléphone (code à vérifier sur l\'écran).');
$('sys-reboot').onclick = () => onSysAction($('sys-reboot'));
$('sys-off').onclick = () => onSysAction($('sys-off'));
$('ls-back').onclick = () => closeLibSearch();
for (const b of document.querySelectorAll('.lback')) b.onclick = libBack;
$('ls-input').addEventListener('input', () => {
  clearTimeout(L.timer);
  L.timer = setTimeout(libSearch, LIB_SEARCH_DELAY_MS);
});
$('ls-input').addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  e.preventDefault();
  const first = $('ls-list').querySelector('.arow');   // Entrée : premier artiste trouvé
  if (first) first.click(); else libSearch();
});
$('r-open').onclick = openRadioSearch;
$('rs-back').onclick = () => closeRadioSearch();
$('rs-input').addEventListener('input', () => {
  clearTimeout(R.timer);
  R.timer = setTimeout(radioSearch, SEARCH_DELAY_MS);   // l'annuaire est sur Internet
});
$('rs-input').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); radioSearch(); } });
$('vol').addEventListener('input', onVolInput);
$('vol').addEventListener('change', onVolChange);
$('dots').innerHTML = PAGES.map((_, i) => `<span${i === curPage ? ' class="on"' : ''}></span>`).join('');
$('pages').addEventListener('scroll', onScroll, { passive: true });
// barre touchée : ouvre Entrées / Sorties, ou revient à l'accueil (on_bar de ui.c)
$('bar').onclick = () => goto(curPage === PAGES.indexOf('io') ? HOME : PAGES.indexOf('io'));
$('bt-pick-no').onclick = () => { $('bt-pick').hidden = true; };
for (const b of document.querySelectorAll('.card.in')) b.onclick = () => onInput(b.dataset.bt === '1');
for (const b of document.querySelectorAll('.card.out')) b.onclick = () => onOutput(b.dataset.out);
window.addEventListener('resize', fit);
if (window.visualViewport) window.visualViewport.addEventListener('resize', fit);
document.addEventListener('visibilitychange', () => {
  // en arrière-plan : plus de relevés (batterie) ; au retour, tout de suite
  if ($('frame').hidden) return;
  if (document.hidden) stopPolling(); else startPolling();
});

// appli installable (manifeste + service worker : sw.js)
if (!HA && 'serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});

if (HA) document.querySelector('.mitem[data-v="phone"]').hidden = true;      // pas de téléphone associé
if (HA || localStorage.getItem(TOKEN)) startApp(); else showPair('ask');
