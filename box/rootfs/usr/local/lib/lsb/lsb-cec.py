#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — HDMI-CEC : pilote l'ampli (Denon) selon le lecteur LMS.

- La box se déclare « lecteur » (Playback) sur /dev/cec0, avec l'adresse
  physique de son entrée sur l'ampli, lue dans l'EDID de l'ampli (lsb_edid.py)
  au démarrage, au rebranchement du câble et à chaque début de lecture : un
  débranchement de quelques secondes n'est pas vu par Linux. EDID illisible :
  la dernière adresse est gardée ; au démarrage, CEC_PHYS_ADDR sert de secours.
- Lecture lancée sur le lecteur LMS CEC_PLAYER : allume l'ampli et le bascule
  sur l'entrée de la box (System Audio Mode Request + Active Source).
- Plus de lecture pendant CEC_STANDBY_MIN minutes : met l'ampli en veille,
  seulement si c'est nous qui l'avons allumé et que la box est toujours la
  source active (personne n'est passé sur une autre entrée entre-temps).
- Ampli qui demande la source active : la box répond si elle joue.
- Touches de télécommande reçues (lecture, pause, stop, suivant, précédent) :
  transmises à LMS.
- Volume (CEC_VOLUME=1) : les lecteurs CEC_VOL_PLAYERS restent à 100 % en
  numérique (bit-perfect) ; leur curseur LMS pilote le volume de l'ampli.
  Le Denon (CEC 1.3a) n'a pas de volume absolu : un appui Volume Up/Down
  + relâchement = 0,5 dB ; touche maintenue (appui répété) = ~5 dB/s.
  Grand écart : maintien jusqu'à 2 dB de la cible, puis appuis simples.
  Un fil « moteur » rattrape toujours la DERNIÈRE consigne.
  Il n'envoie aucun appui sans avoir relu le niveau juste avant (Give Audio
  Status), et monte par petites étapes : une relecture ratée arrête tout.
  Curseur 0 % = CEC_VOL_MIN, 100 % = CEC_VOL_MAX (plafond de sécurité).
  Un changement fait sur l'ampli (bouton, télécommande) est reporté sur les
  curseurs LMS, mais jamais pendant que le moteur travaille (pas de
  ping-pong). Denon : niveau CEC = dB + 80 (34 = -46 dB).

Tous les échanges passent directement par le noyau (lsb_cec.py, sans cec-ctl).

Réglages : /etc/default/lsb-cec ; ceux de l'écran de façade (volume maximum,
veille, allumage) sont dans /var/lib/lsb/audio.json, prioritaire et relu à chaud.
État publié pour lsb-api : /run/lsb-cec/state.json
"""
import json
import os
import sys
import threading
import time
import urllib.request

import lsb_box
import lsb_cec
import lsb_edid
from lsb_cec import UI_VOL_DOWN, UI_VOL_UP, USER_PRESSED, USER_RELEASED


def conf(name, default):
    return os.environ.get(name, default)


DEV = conf('CEC_DEVICE', '/dev/cec0')
PHYS = conf('CEC_PHYS_ADDR', '2.0.0.0')     # secours, remplacée par celle de l'EDID
OSD = conf('CEC_OSD_NAME', 'LOSSLESS BOX')
PLAYER = conf('CEC_PLAYER', lsb_box.HDMI)
AMP = int(conf('CEC_AMP_LA', '5'))
STANDBY_MIN = float(conf('CEC_STANDBY_MIN', '15'))
WAKE = conf('CEC_WAKE', '1') == '1'
KEYS = conf('CEC_KEYS', '1') == '1'
LMS = lsb_box.LMS_RPC
VOLUME = conf('CEC_VOLUME', '1') == '1'
VOL_PLAYERS = [p.strip() for p in
               conf('CEC_VOL_PLAYERS', lsb_box.HDMI).split(',')
               if p.strip()]
VOL_MAX = max(1, min(100, int(conf('CEC_VOL_MAX', '60'))))
VOL_MIN = max(0, min(VOL_MAX - 1, int(conf('CEC_VOL_MIN', '20'))))
# Mesuré sur le Denon AVR-1610 : un appui isolé = 0,5 dB (le CEC donne des dB
# entiers) ; appuis espacés de moins de ~0,1 s ignorés ; touche maintenue
# (répétition 0,3 s) : ~5 dB/s.
KEY_GAP = 0.12
HOLD_REPEAT = 0.3
HOLD_RATE = 5.0       # dB/s en maintien
HOLD_FROM = 5         # écart (dB) à partir duquel on maintient la touche
HOLD_UP_MIN = 5       # montée : étape de 60 % de l'écart entre deux relectures,
HOLD_UP_PART = 0.6    # (au moins 5 dB) : marge si le Denon accélère plus que prévu
SETTLE = 0.3          # attendre que le curseur ne bouge plus (s)...
SETTLE_MAX = 1.0      # ...mais pas plus longtemps
AMP_POLL = 3.0        # relecture du volume de l'ampli quand rien ne bouge (s)
# Présent tant qu'un appareil Bluetooth joue ; contient sa sortie (lsb-bt)
BT_FLAG = '/run/lsb-bt/playing'
HDMI = '/sys/class/drm/card0-HDMI-A-1/status'
OVERRIDE = '/var/lib/lsb/audio.json'
STATE = '/run/lsb-cec/state.json'
QUIET = 4.0           # pas de report ampli -> LMS pendant/après un réglage (s)
POLL = 0.5
# Ampli muet (absent, débranché) : questions de plus en plus espacées (s)
MUTE_DELAYS = (3, 3, 15, 30, 60, 120, 300)


def log(*a):
    print(*a, flush=True)


def lms(params, player=None):
    body = json.dumps({'id': 1, 'method': 'slim.request',
                       'params': [player or PLAYER, params]}).encode()
    req = urllib.request.Request(LMS, body, {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.load(r).get('result', {})


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = False        # la box est la source active
        self.woke_amp = False      # c'est nous qui avons allumé l'ampli
        self.playing = False
        self.last_play = time.monotonic()


S = State()
BUS = None                         # accès au bus CEC (lsb_cec.Cec), ouvert par main()
AMP_TALKED = threading.Event()     # l'ampli vient d'émettre : le réinterroger tout de suite


def amp_power():
    return BUS.power(AMP)


def active_source():
    BUS.transmit(lsb_cec.BROADCAST, [lsb_cec.ACTIVE_SOURCE, *lsb_cec.phys_bytes(PHYS)])


def configure():
    la = BUS.configure(PHYS, OSD)
    if la is None:
        log('Aucune adresse CEC obtenue')
        sys.exit(1)                 # systemd relance dans 10 s
    return la


def refresh_phys():
    """Relit l'adresse dans l'EDID ; reconfigure le CEC seulement si elle a changé."""
    global PHYS
    new = lsb_edid.phys_addr()
    if new is None or new == PHYS:
        return
    old, PHYS = PHYS, new
    with S.lock:
        S.active = S.woke_amp = False
    la = configure()
    log(f'Adresse physique {old} -> {new} (EDID de l\'ampli), adresse logique {la}')


def hdmi_plugged():
    try:
        with open(HDMI) as f:
            return f.read().strip() == 'connected'
    except OSError:
        return False


def next_question(power, mute_polls):
    """Délai avant de redemander à l'ampli s'il est allumé."""
    if power is not None:
        return 15
    return MUTE_DELAYS[min(max(mute_polls, 1), len(MUTE_DELAYS)) - 1]


def wake():
    """Allume l'ampli sur l'entrée de la box et s'annonce source active."""
    was = amp_power()
    BUS.transmit(AMP, [lsb_cec.SYSTEM_AUDIO_REQUEST, *lsb_cec.phys_bytes(PHYS)],
                 reply=lsb_cec.SET_SYSTEM_AUDIO)
    active_source()
    with S.lock:
        S.active = True
        if was != 'on':
            S.woke_amp = True
    if was is None:
        log(f'Lecture : ampli muet, allumage demandé sur {PHYS}')
    else:
        # L'ampli répond pareil qu'il change d'entrée ou non : ne rien affirmer
        log(f'Lecture : ampli {was}, entrée {PHYS} demandée'
            + (' (allumage par la box)' if was != 'on' else ''))


def standby():
    BUS.transmit(AMP, [lsb_cec.STANDBY])
    with S.lock:
        S.active = S.woke_amp = False
    log(f'Pas de lecture depuis {STANDBY_MIN:g} min : ampli en veille')


def db(a):
    return f'{a - 80} dB' if a is not None else '? dB'


class Volume:
    """Curseurs LMS (0-100 %) <-> volume de l'ampli (VOL_MIN..VOL_MAX)."""

    def __init__(self, dev):
        self.dev = dev
        self.cv = threading.Condition()
        self.target = None          # consigne ampli (niveau CEC)
        self.amp = None             # dernier niveau ampli connu
        self.target_at = 0.0        # moment de la dernière consigne
        self.busy = False           # le moteur est en train de régler
        self.quiet_until = 0.0      # pas de report ampli -> LMS avant
        self.lms_known = {}         # dernier volume LMS vu/écrit, par lecteur
        self.next_amp_read = 0.0
        threading.Thread(target=self.motor, daemon=True).start()

    @staticmethod
    def to_amp(v):
        return round(VOL_MIN + v * (VOL_MAX - VOL_MIN) / 100)

    @staticmethod
    def to_lms(a):
        return max(0, min(100, round((a - VOL_MIN) * 100 / (VOL_MAX - VOL_MIN))))

    def read_amp(self, tries=3):
        for i in range(tries):
            if i:
                time.sleep(0.25)
            a = self.dev.audio_status(AMP)
            if a is not None:
                return a
        return None

    # -- moteur : rattrape la dernière consigne --------------------------------
    def motor(self):
        while True:
            with self.cv:
                while self.target is None:
                    self.busy = False
                    self.cv.wait()
                self.busy = True
            self.settle()
            self.reach()

    def settle(self):
        """Laisse le curseur se poser : une seule consigne par geste."""
        t0 = time.monotonic()
        while True:
            now = time.monotonic()
            with self.cv:
                left = min(self.target_at + SETTLE, t0 + SETTLE_MAX) - now
            if left <= 0:
                return
            time.sleep(left)

    def reach(self):
        """Amène l'ampli à la consigne. Aucun appui sans niveau relu juste avant."""
        t0, passes, stuck, start, why = time.monotonic(), 0, 0, None, ''
        prev = None
        while True:
            cur = self.read_amp(6)
            with self.cv:
                self.amp = cur
                target = self.target
                self.quiet_until = time.monotonic() + QUIET
            if cur is None:
                why = ' : niveau illisible, arrêt'
                break
            if start is None:
                start = cur
            if cur == target:
                if not passes:
                    break
                # Arrivé : confirmer, l'ampli peut répondre avec un peu de retard
                time.sleep(0.3)
                again = self.read_amp(6)
                if again is None or again == cur:
                    with self.cv:
                        if self.target == cur:
                            break
                continue
            stuck = stuck + 1 if cur == prev else 0
            if stuck >= 3 or passes >= 25:
                why = ' : l\'ampli ne suit pas, arrêt'
                break
            prev = cur
            diff = abs(target - cur)
            up = target > cur
            ui = UI_VOL_UP if up else UI_VOL_DOWN
            if diff >= HOLD_FROM:
                # Grand écart : touche maintenue (le Denon accélère, ~5 dB/s),
                # arrêt 2 dB avant la cible pour ne pas la dépasser
                d = diff - 2
                if up:
                    d = min(d, max(HOLD_UP_MIN, HOLD_UP_PART * diff))
                self.hold(ui, d / HOLD_RATE, up, target)
            else:
                # Finition : 1 appui = 0,5 dB ; espacés, sinon ignorés
                for _ in range(2 * diff):
                    if not self.still(up, target):
                        break
                    self.dev.key(AMP, ui)
                    time.sleep(KEY_GAP)
            passes += 1
            time.sleep(0.4)
        if passes or why:
            log(f'Ampli : {db(start)} -> {db(cur)} en {passes} passes, '
                f'{time.monotonic() - t0:.1f} s{why}')
        with self.cv:
            self.quiet_until = time.monotonic() + QUIET
            if why or self.target == cur:
                self.target = None      # en échec, step() recalera le curseur

    def still(self, up, target):
        """La consigne demande-t-elle toujours d'aller au moins jusqu'à target ?"""
        with self.cv:
            t = self.target
        return t is not None and (t >= target if up else t <= target)

    def hold(self, ui, secs, up, target):
        """Touche maintenue : User Control Pressed répété (norme : 200-450 ms).

        Relâchée aussitôt si la consigne repart dans l'autre sens."""
        t = time.monotonic()
        while time.monotonic() - t < secs and self.still(up, target):
            if self.dev.transmit(AMP, [USER_PRESSED, ui]) is None:
                break
            time.sleep(HOLD_REPEAT)
        for _ in range(3):
            if self.dev.transmit(AMP, [USER_RELEASED]) is not None:
                break

    def range_changed(self, amp_on):
        """Volume maximum modifié : recaler le curseur, sans jamais monter le son."""
        with self.cv:
            a = self.amp
            if self.target is not None:
                self.target = min(self.target, VOL_MAX)
                a = self.target
        if a is None or not amp_on:
            return
        if a > VOL_MAX:
            self.set_target(VOL_MAX)
        self.lms_set_all(self.to_lms(min(a, VOL_MAX)))

    def set_target(self, a):
        with self.cv:
            self.target = max(VOL_MIN, min(VOL_MAX, a))
            self.target_at = time.monotonic()
            self.quiet_until = time.monotonic() + QUIET
            self.cv.notify()

    # -- LMS -------------------------------------------------------------------
    def lms_get(self, p):
        try:
            return int(float(lms(['mixer', 'volume', '?'], p).get('_volume')))
        except Exception:
            return None

    def lms_set_all(self, v, skip=None):
        for p in VOL_PLAYERS:
            if p != skip and self.lms_known.get(p) != v:
                try:
                    lms(['mixer', 'volume', str(v)], p)
                except Exception:
                    continue
            self.lms_known[p] = v

    def step(self, amp_on):
        # 1. Curseur LMS déplacé -> nouvelle consigne pour le moteur
        for p in VOL_PLAYERS:
            v = self.lms_get(p)
            if v is None:
                continue
            if p not in self.lms_known:
                self.lms_known[p] = v
                continue
            if v != self.lms_known[p]:
                self.lms_known[p] = v
                self.lms_set_all(v, skip=p)
                if amp_on:
                    a = self.to_amp(v)
                    log(f'Curseur LMS {v} % -> consigne ampli {a} ({db(a)})')
                    self.set_target(a)
                return
        # 2. Rien ne bouge depuis un moment : relire l'ampli (bouton, télécommande)
        now = time.monotonic()
        with self.cv:
            idle = not self.busy and self.target is None and now >= self.quiet_until
        if not amp_on or not idle or now < self.next_amp_read:
            return
        self.next_amp_read = now + AMP_POLL
        a = self.read_amp(1)
        if a is None:
            return
        with self.cv:
            if self.busy or self.target is not None:
                return
            first = self.amp is None
            self.amp = a
        # Le curseur a 100 crans pour moins de dB : ne pas le bouger tant qu'il
        # désigne déjà ce niveau (sinon il saute tout seul après un réglage).
        inside = max(VOL_MIN, min(VOL_MAX, a))
        for p in VOL_PLAYERS:
            if p in self.lms_known and self.to_amp(self.lms_known[p]) != inside:
                break
        else:
            return
        if any(self.lms_get(p) != self.lms_known.get(p) for p in VOL_PLAYERS):
            return              # curseur touché entre-temps : il a priorité
        v = self.to_lms(a)
        log(('Volume initial' if first else 'Volume changé sur l\'ampli')
            + f' : {a} ({db(a)}) -> curseurs LMS {v} %'
            + (' (hors plage du curseur)' if a != inside else ''))
        self.lms_set_all(v)


UI_TO_LMS = {                      # codes de touche CEC (User Control)
    0x44: ['play'],
    0x60: ['play'],                # Play Function
    0x46: ['pause', '1'],
    0x61: ['pause'],               # Pause-Play Function
    0x45: ['stop'],
    0x64: ['stop'],                # Stop Function
    0x4b: ['playlist', 'index', '+1'],      # suivant
    0x49: ['playlist', 'index', '+1'],      # avance rapide
    0x4c: ['playlist', 'index', '-1'],      # précédent
    0x48: ['playlist', 'index', '-1'],      # retour rapide
}


def monitor():
    """Lit les messages CEC reçus (diffusés et adressés à la box)."""
    while True:
        dev = None
        try:
            dev = lsb_cec.Cec(DEV)
            for src, _, msg in dev.listen():
                if src == AMP:
                    AMP_TALKED.set()
                if msg:
                    handle(msg[0], msg[1:])
        except OSError as e:
            log('écoute CEC interrompue, relance dans 5 s :', e)
        finally:
            if dev:
                dev.close()
        time.sleep(5)


def handle(op, args):
    if op == lsb_cec.ACTIVE_SOURCE and len(args) >= 2:
        pa = lsb_cec.phys_str(args)
        if pa != PHYS:
            with S.lock:
                if S.active:
                    log(f'Autre source active ({pa}) : la box n\'est plus la source')
                S.active = S.woke_amp = False
    elif op == lsb_cec.ROUTING_CHANGE and len(args) >= 4:
        if lsb_cec.phys_str(args[2:]) != PHYS:
            with S.lock:
                S.active = S.woke_amp = False
    elif op == lsb_cec.REQUEST_ACTIVE_SOURCE:
        with S.lock:
            playing = S.playing
        if playing:
            active_source()
            with S.lock:
                S.active = True
    elif op == lsb_cec.STANDBY:
        with S.lock:
            S.active = S.woke_amp = False
    elif KEYS and op == USER_PRESSED and args:
        cmd = UI_TO_LMS.get(args[0])
        log(f'Touche CEC : 0x{args[0]:02x}' + (f' -> {" ".join(cmd)}' if cmd else ' (ignorée)'))
        if cmd:
            try:
                lms(cmd)
            except Exception as e:
                log('LMS injoignable :', e)


def load_override():
    """Applique les réglages de l'écran ; True si le volume maximum a changé."""
    global VOL_MAX, STANDBY_MIN, WAKE
    old = VOL_MAX
    try:
        with open(OVERRIDE) as f:
            o = json.load(f)
        VOL_MAX = max(VOL_MIN + 1, min(100, int(o.get('vol_max', VOL_MAX))))
        STANDBY_MIN = max(0.0, float(o.get('standby_min', STANDBY_MIN)))
        WAKE = bool(o.get('wake', WAKE))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError, AttributeError) as e:
        log('Réglages de l\'écran illisibles :', e)
    return VOL_MAX != old


def override_mtime():
    try:
        return os.stat(OVERRIDE).st_mtime_ns
    except OSError:
        return 0


def publish(state):
    try:
        with open(STATE + '.tmp', 'w') as f:
            json.dump(state, f)
        os.replace(STATE + '.tmp', STATE)
    except OSError as e:
        log('État non publié :', e)


def bt_on_hdmi():
    try:
        with open(BT_FLAG) as f:
            return f.read() == PLAYER
    except OSError:
        return False


def main():
    global BUS, PHYS
    if not os.path.exists(DEV):
        log(f'{DEV} absent : pilote CEC non chargé')
        sys.exit(1)
    mtime = override_mtime()
    load_override()
    published = None
    BUS = lsb_cec.Cec(DEV)
    found = lsb_edid.phys_addr()
    PHYS = found or PHYS
    la = configure()
    origine = 'lue dans l\'EDID' if found else 'secours, EDID illisible'
    log(f'CEC configuré : adresse physique {PHYS} ({origine}), adresse logique {la}')
    plugged = hdmi_plugged()
    threading.Thread(target=monitor, daemon=True).start()
    vol = Volume(BUS) if VOLUME else None
    amp_on, next_power, mute_polls = False, 0.0, 0
    prev = None
    while True:
        try:
            mode = lms(['mode', '?']).get('_mode')
        except Exception:
            mode = None
        if bt_on_hdmi():
            mode = 'play'       # même effet qu'une lecture LMS : ampli allumé
        now = time.monotonic()
        playing = mode == 'play'
        with S.lock:
            S.playing = playing
            if playing:
                S.last_play = now
            idle = now - S.last_play
            active, woke = S.active, S.woke_amp
        was_plugged, plugged = plugged, hdmi_plugged()
        if (playing and prev != 'play') or (plugged and not was_plugged):
            refresh_phys()
        if playing and prev != 'play' and WAKE:
            wake()
        elif (not playing and active and woke and STANDBY_MIN > 0
              and idle >= STANDBY_MIN * 60):
            standby()
        if vol:
            if AMP_TALKED.is_set():
                AMP_TALKED.clear()
                if mute_polls:              # il était muet : il revient
                    mute_polls, next_power = 0, now
            if now >= next_power or (playing and prev != 'play'):
                if playing and prev != 'play':
                    mute_polls = 0          # il s'allume peut-être : le suivre de près
                power = amp_power()
                mute_polls = mute_polls + 1 if power is None else 0
                # Une question sans réponse (bus occupé) ne veut pas dire éteint :
                # sinon le curseur serait ignoré jusqu'à la question suivante.
                if power is not None or mute_polls >= 3:
                    amp_on = power == 'on'
                next_power = now + next_question(power, mute_polls)
            if override_mtime() != mtime:
                mtime = override_mtime()
                changed = load_override()
                log(f'Réglages de l\'écran : maximum {db(VOL_MAX)}, '
                    f'veille {STANDBY_MIN:g} min, allumage {"oui" if WAKE else "non"}')
                if changed:
                    vol.range_changed(amp_on)
            vol.step(amp_on)
            state = {'amp_on': amp_on, 'level': vol.amp, 'vol_max': VOL_MAX,
                     'standby_min': STANDBY_MIN, 'wake': WAKE}
            if state != published:
                publish(state)
                published = state
        prev = mode
        time.sleep(POLL)


if __name__ == '__main__':
    main()
