#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
"""LOSSLESS SOUND BOX — page d'installation servie par la clé USB.

Le téléphone ouvre http://<adresse de la box>/ et tape le code affiché en façade.
La page contrôle la box, cherche la LSB à suivre et garde les choix dans choix.json.
Ce programme n'a pas accès aux disques (DevicePolicy dans lsb-installeur.service) :
le bouton « Effacer Android et installer » lance lsb-emmc.service, qui fait le travail
et raconte son avancement dans JOURNAL.
"""
import glob, hmac, json, os, re, secrets, socket, subprocess, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
PORT = int(os.environ.get("LSB_PORT", 80))
CHOIX = os.path.join(os.environ.get("STATE_DIRECTORY", ICI), "choix.json")
JOURNAL = os.environ.get("LSB_JOURNAL", "/run/lsb-emmc.log")
MOT_DE_PASSE = os.path.join(os.path.dirname(CHOIX), "root.empreinte")     # système seul ; effacé par lsb-emmc.sh
# serveur : LMS sur la box ; lecteur : suit une autre LSB ; systeme : Debian nu, sans aucun service LSB
ROLES = ("serveur", "lecteur", "systeme")
SORTIES = ("HDMI", "Optique", "Jack", "USB")
VOLUMES = ("ampli", "box")      # en HDMI : son intact réglé par l'ampli, ou volume réglé par la box
ESSAIS = 5                  # codes faux avant d'en changer
ATTENTE = 30                # s de blocage ensuite
VERROU = threading.Lock()


def lire(chemin):
    try:
        with open(chemin, "rb") as f:
            return f.read().replace(b"\0", b" ").decode(errors="replace").strip()
    except OSError:
        return ""


# ---------- code d'accès ----------

class Acces:
    """Code de 4 chiffres affiché en façade ; un jeton par téléphone accepté."""
    def __init__(self):
        self.jetons, self.faux, self.bloque = set(), 0, 0.0
        self.nouveau()

    def nouveau(self):
        self.code = f"{secrets.randbelow(10000):04d}"

    def essayer(self, code):
        """Jeton si le code est bon, None s'il est faux, sinon secondes à attendre."""
        with VERROU:
            reste = self.bloque - time.monotonic()
            if reste > 0:
                return int(reste) + 1
            if hmac.compare_digest(code.encode(), self.code.encode()):
                self.faux = 0
                jeton = secrets.token_urlsafe(24)
                self.jetons.add(jeton)
                return jeton
            self.faux += 1
            if self.faux >= ESSAIS:
                self.faux, self.bloque = 0, time.monotonic() + ATTENTE
                self.nouveau()
            return None


ACCES = Acces()


# ---------- la box ----------

def adresse():
    """Adresse IPv4 de la box sur le réseau, « » sans réseau (rien n'est envoyé)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return ""


def controle():
    """Matériel de la box, lu dans /sys et /proc : [libellé, valeur, bon ou non]."""
    puce = lire("/sys/devices/soc0/soc_id")
    arbre = lire("/proc/device-tree/compatible")
    m = re.search(r"MemTotal:\s+(\d+)", lire("/proc/meminfo"))
    ram = int(m[1]) / 1048576 if m else 0
    emmc = [d for d in glob.glob("/sys/block/mmcblk*") if lire(d + "/device/type") == "MMC"]
    go = int(lire(emmc[0] + "/size") or 0) * 512 / 1e9 if emmc else 0
    wifi = any(lire(p) == "0x8888" for p in glob.glob("/sys/bus/sdio/devices/*/vendor"))
    return [
        ["Processeur", puce or arbre.split(" ")[0] or "inconnu", "s4" in (puce + arbre).lower()],
        ["Mémoire", f"{ram:.1f} Go".replace(".", ","), ram > 1.7],
        ["Stockage interne", f"{go:.1f} Go".replace(".", ",") if go else "introuvable", go > 14],
        ["Wi-Fi", "puce W1" if wifi else "puce inconnue", wifi],
        ["Réseau", adresse() or "pas d'adresse", bool(adresse())],
    ]


# ---------- les LSB de la maison ----------

def chercher_lms(duree=2.0):
    """Appel de découverte de LMS (UDP 3483), comme le fait Squeezelite."""
    vus = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.bind(("", 0))
        fin = time.monotonic() + duree
        prochain = 0.0
        while (reste := fin - time.monotonic()) > 0:
            if time.monotonic() >= prochain:        # un paquet peut se perdre : on répète
                try:
                    s.sendto(b"eNAME\0JSON\0VERS\0", ("255.255.255.255", 3483))
                except OSError:
                    return []
                prochain = time.monotonic() + 0.7
            s.settimeout(min(reste, 0.3))
            try:
                data, (ip, _) = s.recvfrom(1500)
            except TimeoutError:
                continue
            if data[:1] != b"E":
                continue
            champs, i = {}, 1
            while i + 5 <= len(data):
                n = data[i + 4]
                champs[data[i:i + 4].decode("latin1")] = data[i + 5:i + 5 + n].decode(errors="replace")
                i += 5 + n
            port = champs.get("JSON", "")
            vus[ip] = {"ip": ip, "nom": champs.get("NAME") or ip,
                       "port": int(port) if port.isdigit() else 9000}
    for lms in vus.values():
        lms["morceaux"] = morceaux(lms)
    return sorted(vus.values(), key=lambda v: v["nom"])


def morceaux(lms):
    """Nombre de morceaux de cette LSB, None si elle ne répond pas."""
    corps = json.dumps({"id": 1, "method": "slim.request", "params": ["", ["serverstatus", 0, 0]]}).encode()
    try:
        req = urllib.request.Request(f"http://{lms['ip']}:{lms['port']}/jsonrpc.js", corps,
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return int(json.load(r)["result"].get("info total songs", 0))
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ---------- choix ----------

def choix_lus():
    try:
        with open(CHOIX) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def garder_mot_de_passe(mdp):
    """Seule l'empreinte est écrite sur la clé."""
    if not 8 <= len(mdp) <= 64 or not mdp.isprintable():
        raise ValueError("Mot de passe : 8 caractères au moins, 64 au plus.")
    r = subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=mdp + "\n", capture_output=True, text=True, timeout=15)
    if r.returncode or not r.stdout.startswith("$6$"):
        raise ValueError("Mot de passe refusé par la box.")
    with open(os.open(MOT_DE_PASSE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write("root:" + r.stdout.strip() + "\n")
        f.flush()
        os.fsync(f.fileno())


def garder(req):
    role = req.get("role")
    if role not in ROLES:
        raise ValueError("Choisis serveur, lecteur ou système seul.")
    nom = str(req.get("nom", "")).strip()
    lsb = str(req.get("lsb", ""))
    sortie = req.get("sortie")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{0,14}", nom):
        raise ValueError("Nom : 15 lettres, chiffres, espaces ou tirets au plus, sans accent.")
    if role != "lecteur":
        lsb = ""
    else:
        if nom.upper() == "LSB":
            raise ValueError("« LSB » est le nom de la box serveur : choisis-en un autre.")
        try:
            socket.inet_pton(socket.AF_INET, lsb)
        except OSError:
            raise ValueError("Choisis la LSB à suivre.") from None
    if role == "systeme":
        sortie = ""
    elif sortie not in SORTIES:
        raise ValueError("Choisis la sortie du son.")
    volume = req.get("volume") if sortie == "HDMI" else "ampli"
    if role == "systeme":
        garder_mot_de_passe(str(req.get("mdp", "")))
    elif os.path.exists(MOT_DE_PASSE):
        os.remove(MOT_DE_PASSE)
    if volume not in VOLUMES:
        raise ValueError("Choisis qui règle le volume.")
    choix = {"role": role, "nom": nom, "lsb": lsb, "sortie": sortie, "volume": volume}
    with open(CHOIX + ".tmp", "w") as f:
        json.dump(choix, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(CHOIX + ".tmp", CHOIX)
    print("choix gardés :", choix, flush=True)
    return choix


# ---------- installation ----------

def systemctl(*args):
    return subprocess.run(["systemctl", *args], capture_output=True, text=True, timeout=15)


def avance():
    """Où en est l'installation : etat = aucune, cours, finie ou erreur."""
    lignes = lire(JOURNAL).splitlines()
    pas = [m for m in (re.match(r"ETAPE (\d)/(\d) (.*)", x) for x in lignes) if m]
    d = {"etat": "aucune", "pas": int(pas[-1][1]) if pas else 0,
         "total": int(pas[-1][2]) if pas else 6, "texte": pas[-1][3] if pas else "", "role": choix_lus().get("role", "")}
    fautes = [x[9:] for x in lignes if x.startswith("ERREUR : ")]
    if any(x.startswith("FINI") for x in lignes):
        d["etat"] = "finie"
    elif systemctl("is-active", "lsb-emmc").stdout.strip() == "activating":
        d["etat"] = "cours"
    elif fautes:
        d.update(etat="erreur", erreur=fautes[-1])
    elif lignes:
        d.update(etat="erreur", erreur="arrêt inattendu : " + lignes[-1])
    return d


def installer(req):
    if req.get("effacer") is not True:
        raise ValueError("confirmation absente")
    if not choix_lus():
        raise ValueError("Fais d'abord tes choix.")
    if avance()["etat"] in ("cours", "finie"):
        raise ValueError("Installation déjà lancée.")
    print("installation demandée", flush=True)
    r = systemctl("start", "--no-block", "lsb-emmc")
    if r.returncode:
        raise ValueError("lancement impossible : " + r.stderr.strip())
    for _ in range(15):         # parti pour de bon : la page ne doit pas revoir une ancienne erreur
        if systemctl("is-active", "lsb-emmc").stdout.strip() == "activating":
            return
        time.sleep(0.2)


def eteindre():
    if avance()["etat"] != "finie":
        raise ValueError("L'installation n'est pas finie.")
    systemctl("poweroff", "--no-block")


# ---------- page ----------

class Page(BaseHTTPRequestHandler):
    server_version, sys_version = "LSB", ""
    timeout = 15

    def log_message(self, *a):
        pass

    def repondre(self, code, corps, genre="application/json", **entetes):
        if not isinstance(corps, bytes):
            corps = json.dumps(corps, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", genre + "; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in entetes.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(corps)

    def refus(self):
        """Vrai si la demande ne vient pas d'un téléphone accepté (réponse envoyée)."""
        jeton = re.search(r"(?:^|;\s*)lsb=([\w-]+)", self.headers.get("Cookie", ""))
        if jeton and jeton[1] in ACCES.jetons:
            return False
        self.repondre(401, {"erreur": "code demandé"})
        return True

    def hote_connu(self):
        """Adresse IP seulement : un site extérieur ne peut pas se faire passer pour la box."""
        if re.fullmatch(r"[\d.]+(:\d+)?", self.headers.get("Host", "")):
            return True
        self.repondre(403, {"erreur": "ouvre la page par l'adresse affichée en façade"})
        return False

    def do_GET(self):
        if not self.hote_connu():
            return
        if self.path == "/":
            with open(os.path.join(ICI, "page.html"), "rb") as f:
                return self.repondre(200, f.read(), "text/html")
        if self.path not in ("/etat", "/lsb", "/avance"):
            return self.repondre(404, {"erreur": "inconnu"})
        if self.refus():
            return
        if self.path == "/lsb":
            return self.repondre(200, {"lsb": chercher_lms()})
        if self.path == "/avance":
            return self.repondre(200, avance())
        self.repondre(200, {"controle": controle(), "choix": choix_lus()})

    def do_POST(self):
        if not self.hote_connu():
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 2000 or self.headers.get("Content-Type") != "application/json":
                raise ValueError("demande illisible")
            req = json.loads(self.rfile.read(n))
            if not isinstance(req, dict):
                raise ValueError("demande illisible")
        except ValueError:
            return self.repondre(400, {"erreur": "demande illisible"})
        if self.path == "/code":
            r = ACCES.essayer(str(req.get("code", "")))
            if isinstance(r, str):
                return self.repondre(200, {"ok": True},
                                     Set_Cookie=f"lsb={r}; HttpOnly; SameSite=Strict; Path=/")
            if r:
                return self.repondre(429, {"erreur": f"Trop d'essais : attends {r} s, puis lis le nouveau code."})
            return self.repondre(403, {"erreur": "Ce n'est pas le code affiché."})
        if self.path not in ("/choix", "/installer", "/eteindre"):
            return self.repondre(404, {"erreur": "inconnu"})
        if self.refus():
            return
        try:
            if self.path == "/choix":
                if avance()["etat"] in ("cours", "finie"):
                    raise ValueError("Installation déjà lancée.")
                return self.repondre(200, {"choix": garder(req)})
            if self.path == "/installer":
                installer(req)
            else:
                eteindre()
            self.repondre(200, {"ok": True})
        except ValueError as e:
            self.repondre(400, {"erreur": str(e)})


# ---------- façade et télé ----------

def messages(ip, code):
    """Textes qui défilent sur les 4 chiffres : adresse en 4 morceaux, puis code."""
    if not ip:
        return ["LSb", "CAbL"]
    a = ip.split(".")
    return ["LSb", *(f"{x:>3}." for x in a[:3]), f"{a[3]:>3}", "CodE", code]


def tele(ip, code):
    texte = (f"Sur le téléphone : http://{ip}/\r\n\r\n  Code : {code}" if ip
             else "Branche le câble réseau.")
    try:
        with open("/dev/tty1", "w") as f:
            f.write(f"\033[2J\033[H\r\n  LOSSLESS SOUND BOX - installation\r\n\r\n  {texte}\r\n")
    except OSError:
        pass


def facade():
    afficheur, dit = None, None
    try:
        from fd650 import FD650
        afficheur = FD650()
        afficheur.control(True, 8)
    except Exception as e:      # sans afficheur, le code reste lisible à la télé
        print("afficheur absent :", e, flush=True)
    while True:
        ip, code = adresse(), ACCES.code
        if (ip, code) != dit:
            dit = (ip, code)
            print("adresse :", ip or "aucune", flush=True)
            tele(ip, code)
        a = avance()
        for m in {"cours": [f"{a['pas']}-{a['total']}"], "finie": ["Fin"], "erreur": ["Err"]}.get(
                a["etat"], []) or messages(ip, code):
            if afficheur:
                afficheur.show(m)
            time.sleep(2.5 if m == code else 1.3)
            if ACCES.code != code:
                break


if __name__ == "__main__":
    threading.Thread(target=facade, daemon=True).start()
    ThreadingHTTPServer(("", PORT), Page).serve_forever()
