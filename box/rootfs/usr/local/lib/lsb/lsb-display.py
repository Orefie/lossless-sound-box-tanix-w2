#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — afficheur de façade (FD650, 4 chiffres 7 segments).

Affiche l'état de la lecture en interrogeant LMS (JSON-RPC, port 9000) :
  - démarrage        : « LSb »
  - lecture          : « PLAY », LMS ou Bluetooth (le détail est sur l'écran à côté de l'ampli)
  - pause            : « || », puis l'horloge au bout de 10 min
  - arrêt            : « StoP » puis horloge
  - repos            : horloge HH:MM, deux points clignotants
  - clé USB          : « USb » au branchement, « SCAn » pendant le scan LMS
                       (si rien ne joue)
  - messages         : /run/lsb/msg.json {"text", "until"} écrit par d'autres
                       services (télécommande lsb-ir : F  3, u 57, HdMi…),
                       prioritaire tant que « until » n'est pas passé
  - réseau           : messages de lsb-netsetup (/run/lsb/net.json) : -AP-
                       puis le code du point d'accès, en deux moitiés, FiLE, Conn, Err, -16-
  - association      : code à taper sur le téléphone, avant tout le reste (box sans écran)
  - nuit             : luminosité réduite (LSB_NIGHT, par défaut 23h -> 7h)
  - extinction       : « bYE »

Variables d'environnement (voir /etc/default/lsb-display) :
  LSB_BRIGHT_DAY (1-8, défaut 8), LSB_BRIGHT_NIGHT (1-8, défaut 2), LSB_NIGHT ("23-7")
La page Paramètres passe avant (lsb_settings.py), appliquée tout de suite.
"""
import glob, json, os, signal, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fd650 import FD650  # noqa: E402
import lsb_box  # noqa: E402
import lsb_settings  # noqa: E402

LMS = lsb_box.LMS_RPC
NET_FILE = "/run/lsb/net.json"
MSG_FILE = "/run/lsb/msg.json"
PAIR_FILE = "/run/lsb-api/pair.json"     # code d'association d'un téléphone (lsb-api)
BT_FLAG = "/run/lsb-bt/playing"      # présent tant qu'un appareil Bluetooth joue (lsb-bt)
BRIGHT_DAY = int(os.environ.get("LSB_BRIGHT_DAY", 8))
BRIGHT_NIGHT = int(os.environ.get("LSB_BRIGHT_NIGHT", 2))
NIGHT = tuple(int(x) for x in os.environ.get("LSB_NIGHT", "23-7").split("-"))

SAVED = lsb_settings.Watch("display")

PAUSE = " 1I "             # « || » : barres de droite du 2e chiffre, de gauche du 3e
PAUSE_MAX = 600            # s ; ensuite l'horloge


def rpc(player, cmd):
    data = json.dumps({"id": 1, "method": "slim.request", "params": [player, cmd]}).encode()
    req = urllib.request.Request(LMS, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=2) as r:
        return json.load(r).get("result", {})


class Display:
    def __init__(self):
        self.dev = FD650()
        self.last = None
        self.bright = None

    def set_brightness(self, b):
        if b != self.bright:
            self.dev.control(True, b)
            self.bright = b

    def show(self, text, colon=False):
        key = (text, colon)
        if key != self.last:
            self.dev.show(text, colon)
            self.last = key

    def off(self):
        self.dev.control(False)
        self.dev.close()


class State:
    def __init__(self):
        self.player = None        # MAC du lecteur suivi
        self.mode = "stop"
        self.pause_at = 0.0       # début de la pause
        self.queue = []           # messages temporaires [(texte, colon, fin)]
        self.stop_until = 0
        self.mounts = set(glob.glob("/media/usb/*"))
        self.scanning = False


def push(st, *msgs, dur=1.5):
    now = time.monotonic()
    t = max([now] + [m[2] for m in st.queue])
    for m in msgs:
        if m:
            t += dur
            st.queue.append((m, False, t))


def poll(st):
    now = time.monotonic()
    # Clés USB
    mounts = set(glob.glob("/media/usb/*"))
    if mounts - st.mounts:
        push(st, "USb")
    st.mounts = mounts
    if os.path.exists(BT_FLAG):
        st.mode = "play"
        return True
    try:
        srv = rpc("", ["serverstatus", 0, 20])
    except Exception:
        return False
    # LMS peut laisser « rescan » bloqué à 1 après un scan terminé :
    # on n'affiche SCAn que si une étape est réellement en cours (< 100 %).
    st.scanning = False
    if str(srv.get("rescan", "0")) not in ("0", ""):
        prog = rpc("", ["rescanprogress"])
        steps = [s for s in str(prog.get("steps", "")).split(",") if s]
        st.scanning = any(int(prog.get(s, 100) or 0) < 100 for s in steps)
    # ceux de cette box : une autre LSB peut jouer sur le même LMS
    players = [p for p in srv.get("players_loop", []) if p["playerid"].startswith(lsb_box.PREFIX)]
    playing = [p for p in players if p.get("isplaying")]
    if playing:
        cand = [p for p in playing if p["playerid"] == st.player] or playing
        mac = cand[0]["playerid"]
        st.player = mac
    if not st.player:
        st.mode = "stop"
        return True
    mode = rpc(st.player, ["mode", "?"]).get("_mode", "stop")
    if mode == "stop" and st.mode in ("play", "pause"):
        st.stop_until = now + 2
    if mode == "pause" and st.mode != "pause":
        st.pause_at = now
    st.mode = mode
    return True


def net_message():
    """Message réseau de lsb-netsetup : (texte, clignote) ou None."""
    try:
        with open(NET_FILE) as f:
            m = json.load(f)
    except (OSError, ValueError):
        return None
    if m.get("until") and m["until"] < time.time():
        return None
    texts = m.get("text", "").split("|")       # plusieurs : l'un après l'autre, 2 s chacun
    return texts[int(time.monotonic() / 2) % len(texts)], bool(m.get("blink")), len(texts) > 1 or bool(m.get("always"))


def msg_message(path=MSG_FILE):
    """Message prioritaire d'un autre service (lsb-ir…) ou None."""
    try:
        with open(path) as f:
            m = json.load(f)
    except (OSError, ValueError):
        return None
    if not m.get("until") or m["until"] < time.time():
        return None
    return m.get("text", "")


def render(st, disp):
    now = time.monotonic()
    lt = time.localtime()
    conf = SAVED.get()
    h0, h1 = conf.get("from", NIGHT[0]), conf.get("to", NIGHT[1])
    night = (lt.tm_hour >= h0 or lt.tm_hour < h1) if h0 > h1 else (h0 <= lt.tm_hour < h1)
    disp.set_brightness(conf.get("night", BRIGHT_NIGHT) if night else conf.get("day", BRIGHT_DAY))

    msg = msg_message(PAIR_FILE) or msg_message()
    if msg is not None:
        return disp.show(msg)
    st.queue = [m for m in st.queue if m[2] > now]
    if st.queue:
        text, colon, _ = st.queue[0]
        return disp.show(text, colon)
    blink = (now % 1) < 0.5
    net = net_message()
    # Prioritaire, sauf pendant la lecture (2 s toutes les 6 s)
    if net and (net[2] or st.mode != "play" or now % 6 < 2):
        text, nblink, _ = net
        return disp.show(text if (blink or not nblink) else "    ")
    if st.mode == "play":
        return disp.show("PLAY")
    if st.mode == "pause" and now - st.pause_at < PAUSE_MAX:
        return disp.show(PAUSE)
    if st.scanning:
        return disp.show("SCAn" if int(now * 2) % 2 else "    ")
    if now < st.stop_until:
        return disp.show("StoP")
    return disp.show(time.strftime("%H%M", lt), blink)


def main():
    disp = Display()
    disp.set_brightness(BRIGHT_DAY)
    st = State()
    running = True

    def stop(*_):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    disp.show("LSb")
    time.sleep(2)
    next_poll = 0
    while running:
        now = time.monotonic()
        if now >= next_poll:
            try:
                poll(st)
            except Exception as e:          # LMS en cours de démarrage, etc.
                print("poll:", e, file=sys.stderr)
            next_poll = now + 1.0
        render(st, disp)
        time.sleep(0.1)
    disp.show("bYE")
    time.sleep(1.5)
    disp.off()


if __name__ == "__main__":
    main()
