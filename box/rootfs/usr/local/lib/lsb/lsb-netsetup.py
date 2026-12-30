#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — configuration Wi-Fi simple (première utilisation).

Service (sans argument) :
  - si la box n'a aucun réseau (ni Ethernet, ni Wi-Fi connu) pendant
    LSB_NET_BOOT_GRACE s au démarrage (LSB_NET_LOST_GRACE s ensuite), elle
    ouvre le point d'accès « LSB-Setup » (sur p2p0 : wlan0 reste libre pour
    scanner et se connecter), protégé par un code de 8 chiffres tiré à chaque
    ouverture et affiché en façade : -AP-, 4 chiffres, puis 4 chiffres ;
  - lsb-api y sert la page Paramètres (http://10.42.0.1/, identifiant et mot de
    passe), qui s'ouvre toute seule ; lsb-config fait la connexion ;
  - il se ferme dès que la box a du réseau (Wi-Fi configuré, réseau connu
    revenu, ou câble branché) ; afficheur : la fin de l'adresse IP (ex. -16-).

Forcé :    lsb-netsetup.py --setup   (demande au service d'ouvrir le point
           d'accès même avec du réseau ; le Wi-Fi de la maison est mis de côté.
           Il se ferme une fois le Wi-Fi connecté, ou après 10 min)

Clé USB :  lsb-netsetup.py --usb /media/usb/<clé>/wifi.txt
  wifi.txt :  SSID=MonReseau
              PASSWORD=MonMotDePasse        (HIDDEN=1 pour un réseau masqué)
  (ou simplement : nom du réseau sur la 1re ligne, mot de passe sur la 2e)
"""
import fcntl, json, os, re, secrets, subprocess, sys, time

AP_SSID = os.environ.get("LSB_AP_SSID", "LSB-Setup")
AP_CON = "lsb-setup"
AP_IP = "10.42.0.1"
AP_IFS = ("p2p0", "wlan0")
WIFI_IF = "wlan0"
BOOT_GRACE = int(os.environ.get("LSB_NET_BOOT_GRACE", 45))
LOST_GRACE = int(os.environ.get("LSB_NET_LOST_GRACE", 300))
NET_FILE = "/run/lsb/net.json"          # lu par lsb-display
LOCK_FILE = "/run/lsb/wifi.lock"
FORCE_FILE = "/run/lsb/force-setup"     # créé par --setup
AP_FILE = "/run/lsb/ap.json"            # point d'accès ouvert : lu par lsb-api et lsb-config
SCAN_FILE = "/run/lsb/wifi-scan.json"   # réseaux vus juste avant de l'ouvrir
CERT = "/usr/local/lib/lsb/lsb-cert.sh"
DONE_SECS = 25                          # connectée : temps laissé à la page pour le dire
FORCED_SECS = 600


SUFFIX_5G = " (5 GHz)"
PENDING = "/run/lsb-config/pending"  # lsb-config essaie un réglage réseau : ne pas s'en mêler
BT_FLAG = "/run/lsb-bt/playing"     # écrit par lsb-bt pendant une lecture
HOT_DRIVER = "/sys/module/aml_w1_mac80211"  # ce pilote change de borne sans se déconnecter
MIN_5G = -65                        # dBm ; wpa_supplicant ne quitte une borne que sous -70


def log(*a):
    print(*a, flush=True)


def nm(*args, timeout=30):
    try:
        return subprocess.run(["nmcli", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 1, "", "timeout")


def split_t(line):
    """Découpe une ligne nmcli -t (séparateur ':', échappement '\\:')."""
    out, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur += ch; esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            out.append(cur); cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


# --- afficheur -------------------------------------------------------------
def display(text, blink=False, dur=0):
    os.makedirs(os.path.dirname(NET_FILE), exist_ok=True)
    tmp = NET_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"text": text, "blink": blink, "until": time.time() + dur if dur else 0}, f)
    os.replace(tmp, NET_FILE)


def unlink(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def display_clear():
    unlink(NET_FILE)


def ip_label(ip):
    last = (ip or "").split("/")[0].split(".")[-1]
    return f"-{last}-" if len(last) <= 2 else f"-{last}"


# --- réseau ----------------------------------------------------------------
def online(types=("ethernet", "wifi")):
    """Vrai si Ethernet ou Wi-Fi client est connecté (le point d'accès ne compte pas)."""
    for line in nm("-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev").stdout.splitlines():
        dev, typ, state, con = (split_t(line) + ["", "", "", ""])[:4]
        if typ in types and state == "connected" and con != AP_CON:
            return True
    return False


def radio_on():
    """Wi-Fi coupé dans les Paramètres : le remettre. Vrai s'il l'était."""
    if nm("radio", "wifi").stdout.strip() != "disabled":
        return False
    log("Plus aucun réseau : Wi-Fi réactivé")
    nm("radio", "wifi", "on")
    return True


def ip_of(dev):
    return nm("-g", "IP4.ADDRESS", "dev", "show", dev).stdout.strip().split("|")[0]


def scan():
    r = nm("-t", "-f", "SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "ifname", WIFI_IF,
           "--rescan", "yes", timeout=30)
    best = {}
    for line in r.stdout.splitlines():
        ssid, sig, sec = (split_t(line) + ["", "0", ""])[:3]
        if not ssid or ssid == AP_SSID:
            continue
        sig = int(sig or 0)
        if ssid not in best or sig > best[ssid]["signal"]:
            best[ssid] = {"ssid": ssid, "signal": sig, "secure": bool(sec and sec != "--")}
    return sorted(best.values(), key=lambda n: -n["signal"])


def wifi_profiles(ssid):
    names = []
    for line in nm("-t", "-f", "NAME,TYPE", "con", "show").stdout.splitlines():
        name, typ = (split_t(line) + [""])[:2]
        if typ == "802-11-wireless" and name != AP_CON:
            if nm("-g", "802-11-wireless.ssid", "con", "show", name).stdout.strip() == ssid:
                names.append(name)
    return names


def wpa(*args):
    try:
        return subprocess.run(["wpa_cli", "-i", WIFI_IF, *args], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def wpa_status():
    return dict(l.split("=", 1) for l in wpa("status").splitlines() if "=" in l)


def best_5ghz(ssid):
    """Meilleure borne 5 GHz du réseau, assez forte : (signal, BSSID), ou None."""
    found = []
    for line in wpa("scan_results").splitlines():
        f = line.split("\t")
        if len(f) == 5 and f[4] == ssid and f[1].isdigit() and 5000 < int(f[1]) < 5900 and int(f[2]) >= MIN_5G:
            found.append((int(f[2]), f[0]))
    return max(found, default=None)


class Hot5GHz:
    """Ramène la box en 5 GHz sans la déconnecter (pilote mac80211, bande automatique).

    Au démarrage, wpa_supplicant choisit seul la 5 GHz. Mais une fois en 2,4 GHz avec
    un bon signal, il ne cherche mieux qu'une fois par jour. Recherche après 30 s,
    puis de plus en plus rarement (10 min au plus) tant que la 5 GHz ne tient pas.
    """
    FIRST, MAX = 30, 600

    def __init__(self):
        self.wait, self.due, self.since5 = self.FIRST, None, None

    def tick(self, now):
        st = wpa_status()
        if st.get("wpa_state") != "COMPLETED" or st.get("mode") != "station":
            return
        if int(st.get("freq", 0)) >= 5000:
            self.since5 = self.since5 or now
            if now - self.since5 >= self.MAX:
                self.wait = self.FIRST          # la 5 GHz tient : on repart de zéro
            self.due = None
            return
        self.since5 = None
        if self.due is None:
            self.due = now + self.wait
        if now < self.due:
            return
        self.wait = min(self.wait * 2, self.MAX)
        self.due = now + self.wait
        act = nm("-g", "GENERAL.CONNECTION", "dev", "show", WIFI_IF).stdout.strip()
        if nm("-g", "802-11-wireless.band", "con", "show", act).stdout.strip() == "bg":
            return                              # 2,4 GHz imposée dans les Paramètres
        nm("-t", "-f", "SSID", "dev", "wifi", "list", "ifname", WIFI_IF, "--rescan", "yes")
        best = best_5ghz(st.get("ssid"))
        if not best:
            log(f"En 2,4 GHz, pas de 5 GHz assez forte ; prochaine recherche dans {self.wait} s")
            return
        wpa("roam", best[1])
        for _ in range(16):
            time.sleep(0.5)
            st = wpa_status()
            if st.get("wpa_state") == "COMPLETED" and int(st.get("freq", 0)) >= 5000:
                log(f"Passage en 5 GHz réussi ({best[0]} dBm)")
                return
        log("Passage en 5 GHz raté")


def prefer_5ghz(last_try):
    """Garde la box en 5 GHz quand le réseau l'offre ; renvoie l'heure du dernier essai.

    En 2,4 GHz, le Wi-Fi brouille le Bluetooth de la même puce (plus de la moitié
    des paquets audio perdus). Un profil « 5 GHz » prioritaire double le profil
    d'origine, qui reste en secours. Le pilote W1 rate souvent le passage à chaud :
    on ne force une connexion neuve que si elle est utile (démarrage, ou
    Bluetooth en lecture), au plus toutes les 10 min. Une fois connecté, la liste
    des réseaux perd vite la borne 5 GHz : on relance une recherche avant de
    conclure qu'elle est absente.
    """
    now = time.monotonic()
    band5, on24 = False, False
    act = ""
    for line in nm("-t", "-f", "NAME,TYPE", "con", "show", "--active").stdout.splitlines():
        name, typ = (split_t(line) + [""])[:2]
        if typ == "802-11-wireless" and name != AP_CON:
            act = name
    if not act:
        return last_try
    if not act.endswith(SUFFIX_5G) and nm("-g", "802-11-wireless.band", "con", "show", act).stdout.strip() in ("a", "bg"):
        return last_try                     # bande imposée dans les Paramètres
    ssid = nm("-g", "802-11-wireless.ssid", "con", "show", act).stdout.strip()
    bt = os.path.exists(BT_FLAG)
    due = now - last_try >= 600 and (now < 300 or bt)
    for rescan in ("no", "yes"):
        for line in nm("-t", "-f", "ACTIVE,SSID,FREQ,SIGNAL", "dev", "wifi", "list", "ifname", WIFI_IF,
                       "--rescan", rescan).stdout.splitlines():
            active, name, freq, sig = (split_t(line) + [""] * 4)[:4]
            mhz = int(freq.split()[0]) if freq else 0
            if name != ssid:
                continue
            if active == "yes" and mhz < 5000:
                on24 = True
            if 5000 < mhz < 5900 and int(sig or 0) >= 40:
                band5 = True
        if band5 or not (on24 and due):
            break
    if not band5:
        if on24 and due:
            log("En 2,4 GHz, pas de 5 GHz en vue")
        # pendant une lecture, une recherche toutes les 10 min suffit
        return now if on24 and due and bt else last_try
    twin = act if act.endswith(SUFFIX_5G) else act + SUFFIX_5G
    if twin not in wifi_profiles(ssid):
        if nm("con", "clone", act, twin).returncode != 0:
            return last_try
        nm("con", "mod", twin, "802-11-wireless.band", "a", "connection.autoconnect", "yes",
           "connection.autoconnect-priority", "20", "connection.autoconnect-retries", "1")
        log(f"Profil 5 GHz créé pour {ssid}")
    if on24 and due:
        ok = nm("-w", "25", "con", "up", twin).returncode == 0
        log("Passage en 5 GHz :", "réussi" if ok else "raté, retour en 2,4 GHz")
        if not ok:
            nm("-w", "40", "con", "up", act, timeout=50)
        return time.monotonic()
    return last_try


def connect(ssid, psk, hidden=False):
    """Crée le profil Wi-Fi et s'y connecte. Retourne (ok, ip ou message)."""
    os.makedirs(os.path.dirname(LOCK_FILE), exist_ok=True)
    if radio_on():
        time.sleep(3)
    with open(LOCK_FILE, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for old in wifi_profiles(ssid):
            nm("con", "delete", old)
        name = f"wifi-{ssid}"
        args = ["con", "add", "type", "wifi", "ifname", WIFI_IF, "con-name", name, "ssid", ssid,
                "connection.autoconnect", "yes", "connection.autoconnect-priority", "10",
                "ipv6.method", "disabled"]
        if psk:
            args += ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", psk]
        if hidden:
            args += ["802-11-wireless.hidden", "yes"]
        r = nm(*args)
        if r.returncode != 0:
            return False, "Paramètres refusés (mot de passe de 8 caractères minimum ?)"
        r = nm("con", "up", name, timeout=60)
        if r.returncode != 0:
            nm("con", "delete", name)
            err = (r.stderr + r.stdout).lower()
            if "secrets" in err or "password" in err or "802.1x" in err:
                return False, "Mot de passe incorrect"
            if "no network" in err or "not found" in err:
                return False, "Réseau introuvable"
            return False, "Connexion impossible"
        return True, ip_of(WIFI_IF)


def ap_active():
    return AP_CON in nm("-t", "-f", "NAME", "con", "show", "--active").stdout.splitlines()


def ap_up(code):
    nm("con", "delete", AP_CON)
    for ifc in AP_IFS:
        nm("con", "add", "save", "no", "type", "wifi", "ifname", ifc, "con-name", AP_CON, "autoconnect", "no",
           "ssid", AP_SSID, "mode", "ap", "802-11-wireless.band", "bg",
           "wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.proto", "rsn", "wifi-sec.pairwise", "ccmp",
           "wifi-sec.group", "ccmp", "wifi-sec.pmf", "disable", "wifi-sec.psk", code,
           "ipv4.method", "shared", "ipv4.addresses", f"{AP_IP}/24", "ipv6.method", "disabled")
        if nm("con", "up", AP_CON, timeout=45).returncode == 0:
            return ifc
        nm("con", "delete", AP_CON)
    return None


def ap_down():
    nm("con", "down", AP_CON)
    nm("con", "delete", AP_CON)


# --- point d'accès ---------------------------------------------------------
def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(data, f)
    os.replace(path + ".tmp", path)


def show_code(code):
    display(f"-AP-|{code[:4]}|{code[4:]}")


def enter_setup(forced):
    """Ouvre LSB-Setup ; renvoie son code, ou None. lsb-api y sert la page Paramètres."""
    log("Ouverture du point d'accès", AP_SSID, "(demandé)" if forced else "(aucun réseau)")
    write_json(SCAN_FILE, scan())            # avant que le point d'accès n'occupe la radio
    if forced:
        # une seule radio : le Wi-Fi de la maison imposerait son canal
        nm("dev", "disconnect", WIFI_IF)
    code = f"{secrets.randbelow(10 ** 8):08d}"
    ifc = ap_up(code)
    if not ifc:
        log("Impossible d'ouvrir le point d'accès")
        leave_setup()
        return None
    log("Point d'accès actif sur", ifc)
    write_json(AP_FILE, {"ip": AP_IP, "ifname": ifc})
    show_code(code)
    return code


def leave_setup():
    log("Fermeture du point d'accès")
    unlink(AP_FILE)
    ap_down()
    display_clear()
    if ip_of(WIFI_IF):
        display(ip_label(ip_of(WIFI_IF)), dur=30)
    elif ip_of("eth0"):
        display(ip_label(ip_of("eth0")), dur=30)
    # « disconnect » empêche la connexion automatique : la redemander
    if not ip_of(WIFI_IF) and any(True for _ in saved_wifi()):
        nm("-w", "0", "dev", "connect", WIFI_IF)


def saved_wifi():
    for line in nm("-t", "-f", "NAME,TYPE", "con", "show").stdout.splitlines():
        name, typ = (split_t(line) + [""])[:2]
        if typ == "802-11-wireless" and name != AP_CON:
            yield name


def service():
    ever_online = False
    offline_since = None
    code = None            # point d'accès ouvert
    forced = False         # demandé (--setup) : l'Ethernet ne le referme pas
    opened = done_at = 0
    last_5g, next_5g = -600.0, 0.0
    hot = Hot5GHz()
    unlink(AP_FILE)
    if ap_active():                          # reste d'une exécution précédente
        ap_down()
    while True:
        now = time.monotonic()
        if os.path.exists(FORCE_FILE):
            unlink(FORCE_FILE)
            if not code:
                code, forced, opened, done_at = enter_setup(True), True, now, 0
        busy = os.path.exists(PENDING)       # lsb-config essaie un réseau
        on = online(("wifi",) if code and forced else ("ethernet", "wifi"))
        if not code:
            if on:
                if not ever_online or offline_since:
                    subprocess.run([CERT], stdout=subprocess.DEVNULL)    # nouvelle adresse ?
                ever_online = True
                offline_since = None
            else:
                offline_since = offline_since or now
                grace = LOST_GRACE if ever_online else BOOT_GRACE
                if now - offline_since >= grace and radio_on():
                    offline_since = None         # d'abord le réseau connu, s'il est là
                elif now - offline_since >= grace:
                    code, forced, opened, done_at = enter_setup(False), False, now, 0
                    if not code:
                        offline_since = now      # réessaie plus tard
        elif on and not busy:
            done_at = done_at or now
            if now - done_at > DONE_SECS:        # laisse la page afficher la nouvelle adresse
                leave_setup()
                code, offline_since = None, now  # « now » : refait le certificat au tour suivant
        elif forced and not busy and now - opened > FORCED_SECS:
            log("Personne ne s'en est servi")
            leave_setup()
            code, offline_since = None, None
        else:
            done_at = 0
            if not busy and not ap_active():     # tombé : même code
                nm("con", "up", AP_CON, timeout=45)
            try:
                cur = json.load(open(NET_FILE))
                if cur.get("until") and cur["until"] < time.time():
                    show_code(code)
            except (OSError, ValueError):
                show_code(code)
        if not code and on and now >= next_5g and not os.path.exists(PENDING):
            if os.path.isdir(HOT_DRIVER):
                hot.tick(now)
                next_5g = time.monotonic() + 10
            else:                                # ancien pilote : reconnexion par profil jumeau
                last_5g = prefer_5ghz(last_5g)
                next_5g = time.monotonic() + 30
        if not code:
            # Efface les messages expirés (mais pas « Conn » d'une connexion par
            # clé USB en cours, qui finit toujours par un message daté)
            try:
                cur = json.load(open(NET_FILE))
                if (cur.get("until") and cur["until"] < time.time()) or (cur.get("text", "").startswith("-AP-") and not cur.get("always")):
                    display_clear()
            except (OSError, ValueError):
                pass
        time.sleep(3)


# --- clé USB ---------------------------------------------------------------
def read_wifi_file(path):
    raw = open(path, "rb").read().decode("utf-8-sig", errors="replace")
    lines = [l.strip() for l in raw.replace("\r", "\n").split("\n") if l.strip() and not l.strip().startswith("#")]
    kv = {}
    for l in lines:
        m = re.match(r"^([A-Za-zéÉ_ ]+?)\s*[=:]\s*(.*)$", l)
        if m:
            kv[m.group(1).strip().upper().replace(" ", "")] = m.group(2).strip().strip('"').strip("'")
    ssid = kv.get("SSID") or kv.get("RESEAU") or kv.get("RÉSEAU") or kv.get("WIFI") or kv.get("NOM")
    psk = next((kv[k] for k in ("PASSWORD", "PASS", "PSK", "MOTDEPASSE", "MDP", "CLE", "CLÉ", "KEY") if k in kv), None)
    hidden = kv.get("HIDDEN", kv.get("MASQUE", "")).lower() in ("1", "yes", "oui", "true")
    if not ssid and lines:                   # format simple : 2 lignes
        ssid = lines[0]
        psk = lines[1] if len(lines) > 1 else ""
    return ssid, psk or "", hidden


def usb(path):
    try:
        ssid, psk, hidden = read_wifi_file(path)
    except OSError as e:
        log("wifi.txt illisible :", e); return 1
    if not ssid:
        log("wifi.txt : aucun nom de réseau trouvé"); display("Err ", dur=4); return 1
    # Déjà configuré avec le même mot de passe et connecté : rien à faire
    for name in wifi_profiles(ssid):
        same = nm("-s", "-g", "802-11-wireless-security.psk", "con", "show", name).stdout.strip() == psk
        active = name in nm("-t", "-f", "NAME", "con", "show", "--active").stdout.splitlines()
        if same and active:
            log(f"wifi.txt : « {ssid} » déjà configuré et connecté"); return 0
    log(f"wifi.txt : connexion à « {ssid} »")
    display("FiLE", dur=2); time.sleep(2)
    display("Conn", blink=True)
    ok, info = connect(ssid, psk, hidden)
    if ok:
        log(f"wifi.txt : connecté ({info})"); display(ip_label(info), dur=30); return 0
    log(f"wifi.txt : échec ({info})"); display("Err ", dur=6); return 1


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--usb":
        sys.exit(usb(sys.argv[2]))
    if len(sys.argv) == 2 and sys.argv[1] == "--setup":
        os.makedirs(os.path.dirname(FORCE_FILE), exist_ok=True)
        open(FORCE_FILE, "w").close()
        print(f"Point d'accès « {AP_SSID} » demandé (ouverture sous 3 s) : http://{AP_IP}/")
        sys.exit(0)
    service()
