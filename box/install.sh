#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — installation / remise en conformité de la box.
# Idempotent : peut être relancé sans risque.
#
# Usage (sur la box, en root) :  sh install.sh                     LSB complète, ou rôle déjà choisi
#                                 sh install.sh --lecteur NOM IP    lecteur seul, sur le LMS de la LSB à l'adresse IP
# Le dossier box/ du dépôt doit être copié tel quel (install.sh, rootfs/, dts/, tools/, veille/…).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
KVER=$(uname -r)
REBOOT=""
KVEILLE=6.18.71-LSB-1.4   # noyau maison (étape 12), livré avec ses modules
# LSB_IMAGE=1 : lancé dans l'image, sur le PC (box/installeur/fabriquer-image.sh). Rien ne
# démarre et le noyau visé est le nôtre ; le rôle est appliqué plus tard, sur la box.
IMAGE=${LSB_IMAGE:-}
[ -z "$IMAGE" ] || KVER=$KVEILLE
log() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
need_reboot() { REBOOT="$REBOOT\n  - $*"; }
# Ophub livre ses unités activées sous forme de fichiers ordinaires dans *.wants/,
# que systemd ignore : on les supprime avant un vrai « systemctl enable ».
fix_wants() { W=/etc/systemd/system/multi-user.target.wants/$1; [ -e "$W" ] && [ ! -L "$W" ] && rm -f "$W"; true; }

# ---------------------------------------------------------------------------
# Rôle de la box : /etc/default/lsb-box absent = LSB complète. Sinon lecteur seul, sans LMS
# ni NAS : la musique vient du LMS d'une autre LSB. Écrit ici, une seule fois, depuis
# --lecteur ou depuis les choix de la page d'installation (/etc/lsb/installation.json).
BOX=/etc/default/lsb-box
if [ "${1:-}" = --lecteur ]; then
    NOM=${2:?nom de la box}; IP_LMS=${3:?adresse de la LSB à suivre}
elif [ $# = 0 ] && [ ! -f $BOX ] && [ -f /etc/lsb/installation.json ]; then
    lu() { python3 -c 'import json,sys; print(json.load(open("/etc/lsb/installation.json"))[sys.argv[1]])' "$1"; }
    [ "$(lu role)" != systeme ] || { echo "Box installée en système seul : rien à faire ici." >&2; exit 2; }
    NOM=$(lu nom); IP_LMS=$(lu lsb)
elif [ $# != 0 ]; then
    echo "Usage : sh install.sh [--lecteur NOM IP]" >&2; exit 2
fi
ROLE_BOX=$HERE/rootfs/usr/local/sbin/lsb-role
[ -z "${NOM:-}" ] || sh "$ROLE_BOX" --creer lecteur "$NOM" "$IP_LMS"
LSB_NOM=LSB LSB_MAC=02:4c:53:42:00 LMS_HOST=127.0.0.1
[ ! -f $BOX ] || . $BOX
if [ "$LMS_HOST" = 127.0.0.1 ]; then ROLE=complete; else ROLE=lecteur; fi
log "Rôle : $ROLE, lecteurs « $LSB_NOM … » ($LSB_MAC), LMS $LMS_HOST"
if [ $ROLE = lecteur ] && ! curl -s -m 5 -o /dev/null "http://$LMS_HOST:9000/"; then
    echo "LMS ne répond pas sur $LMS_HOST : réveille la LSB à suivre, puis relance." >&2; exit 1
fi
# Dossiers absents d'un Debian minimal
mkdir -p /lib/modules /lib/firmware /boot/dtb/amlogic /etc/modprobe.d /etc/modules-load.d /etc/sysctl.d /etc/udev/rules.d \
    /usr/local/lib/lsb /usr/local/sbin
install -D -m 0644 "$HERE/rootfs/usr/local/lib/lsb/lsb_box.py" /usr/local/lib/lsb/lsb_box.py

# ---------------------------------------------------------------------------
log "1. Paquets de base"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
    alsa-utils squeezelite curl ca-certificates python3 python3-yaml python3-libgpiod \
    device-tree-compiler dnsmasq-base bluez \
    cifs-utils ethtool iw u-boot-tools xz-utils >/dev/null

# ---------------------------------------------------------------------------
log "1b. Allègement : strict nécessaire pour un lecteur audio"
# Paquets inutiles sur la box (compilation, VPN, outils de diagnostic, thème
# de boot, zsh, rsyslog, mises à jour automatiques…). Conservés exprès :
# u-boot-tools (mkimage), dosfstools/rsync/mmc-utils (armbian-install),
# device-tree-compiler (DTB), cifs-utils/nfs-common (NAS), chrony (horloge).
PURGE_PKGS="build-essential gcc g++ cpp make gcc-14 g++-14 cpp-14 libstdc++-14-dev
 libc6-dev linux-libc-dev dkms git git-man armbian-zsh zsh zsh-common armbian-config
 openvpn network-manager-openvpn wireguard-tools iperf3 vnstat smartmontools stress
 evtest mtd-utils screen tmux iotop rsyslog unattended-upgrades rng-tools-debian
 man-db manpages plymouth plymouth-label plymouth-themes armbian-plymouth-theme
 avahi-autoipd btrfs-progs ntfs-3g aptitude aptitude-common unicode-data"
TO_PURGE=""
for p in $PURGE_PKGS; do dpkg -s "$p" >/dev/null 2>&1 && TO_PURGE="$TO_PURGE $p"; done
if [ -n "$TO_PURGE" ]; then
    apt-get purge -y -qq --autoremove $TO_PURGE >/dev/null
    apt-get clean
    echo "Retirés :$TO_PURGE"
fi
# Système en français ; les services lsb-*, eux, restent en langue neutre : ils
# lisent les réponses de nmcli et compagnie
install -D -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-.service.d/langue.conf" /etc/systemd/system/lsb-.service.d/langue.conf
if ! grep -q "^LANG=fr_FR.UTF-8" /etc/default/locale 2>/dev/null; then
    sed -i 's/^# *\(fr_FR.UTF-8 UTF-8\)/\1/' /etc/locale.gen
    locale-gen >/dev/null
    printf 'LANG=fr_FR.UTF-8\n' > /etc/default/locale
fi
# Services et minuteries inutiles
for u in rpcbind.service rpcbind.socket nfs-blkmap.service e2scrub_reap.service \
         apt-daily.timer apt-daily-upgrade.timer e2scrub_all.timer dpkg-db-backup.timer; do
    systemctl disable --now "$u" >/dev/null 2>&1 || true
done
rm -f /etc/cron.d/armbian-updates /etc/cron.d/armbian-check-battery
# Reste d'armbian-ramlog : remettait le journal en RAM au démarrage et tous les quarts d'heure
rm -f /etc/cron.d/armbian-truncate-logs
[ ! -f /etc/default/armbian-ramlog ] || sed -i 's/^ENABLED=.*/ENABLED=false/' /etc/default/armbian-ramlog
# Journal sur l'eMMC, 50 Mo au plus : il survit à un plantage
mkdir -p /etc/systemd/journald.conf.d
install -m 0644 "$HERE/rootfs/etc/systemd/journald.conf.d/lsb.conf" /etc/systemd/journald.conf.d/
systemctl restart systemd-journald
journalctl --flush
# Témoin Wi-Fi : relevé du pilote sur l'eMMC si le routeur ne répond plus
install -D -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-temoin-wifi.sh" /usr/local/lib/lsb/lsb-temoin-wifi.sh
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-temoin-wifi.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-temoin-wifi.service >/dev/null 2>&1
systemctl restart lsb-temoin-wifi.service
# Wi-Fi : zone radio France (5 GHz en scan actif), lue au chargement de cfg80211
install -m 0644 "$HERE/rootfs/etc/modprobe.d/lsb-regdom.conf" /etc/modprobe.d/
# base des pays signée par Linux : notre noyau n'a pas la clé de Debian et refuserait la sienne
update-alternatives --set regulatory.db /lib/firmware/regulatory.db-upstream
install -m 0644 "$HERE/rootfs/etc/sysctl.d/90-lsb-reseau.conf" /etc/sysctl.d/
sysctl -q -p /etc/sysctl.d/90-lsb-reseau.conf
# IPv6 : NetworkManager le remet sur chaque prise, c'est donc à lui de le couper
# (connexions déjà faites : pris à la prochaine connexion, sans coupure)
if [ -n "$IMAGE" ]; then
    install -D -m 0600 "$HERE/rootfs/etc/NetworkManager/system-connections/lsb-cable.nmconnection" \
        /etc/NetworkManager/system-connections/lsb-cable.nmconnection
else
    nmcli -t -f UUID,TYPE con show | sed -nE 's/:802-(3-ethernet|11-wireless)$//p' | while read -r u; do
        [ "$(nmcli -g ipv6.method con show "$u")" = disabled ] || nmcli con mod "$u" ipv6.method disabled
    done
fi
# Heure servie au réseau local (l'écran de façade se règle sur la box)
install -D -m 0644 "$HERE/rootfs/etc/chrony/conf.d/lsb-lan.conf" /etc/chrony/conf.d/lsb-lan.conf
systemctl restart chrony 2>/dev/null || true
# Réglages audio : gouverneur du CPU (schedutil, voir lsb-tune.sh)
install -m 0755 "$HERE/rootfs/usr/local/sbin/lsb-tune.sh" /usr/local/sbin/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-tune.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now lsb-tune.service >/dev/null 2>&1

# ---------------------------------------------------------------------------
if [ -n "$IMAGE" ]; then
    log "12. Noyau maison (avant le reste : l'image ne démarre que sur lui)"
    RC=0; sh "$HERE/veille/install-veille.sh" || RC=$?
    [ $RC = 0 ] || [ $RC = 10 ] || exit $RC
    # Pas encore de connexion filaire à régler : le réveil par le câble devient le réglage d'office
    for f in NetworkManager/conf.d/lsb-reveil.conf NetworkManager/conf.d/lsb-wifi.conf modprobe.d/lsb-w1.conf \
             systemd/system/w1-wireless.service systemd/system.conf.d/lsb.conf systemd/sleep.conf.d/lsb.conf \
             systemd/system/bluetooth.service.d/lsb.conf udev/rules.d/90-alsa-restore.rules; do
        install -D -m 0644 "$HERE/rootfs/etc/$f" "/etc/$f"
    done
    install -D -m 0755 "$HERE/rootfs/etc/initramfs-tools/hooks/edid" /etc/initramfs-tools/hooks/edid
fi

# ---------------------------------------------------------------------------
log "2. DTB maison (S/PDIF optique) : meson-s4-s905w2-tanix_w2-lsb.dtb"
DTB=meson-s4-s905w2-tanix_w2-lsb.dtb
dtc -q -I dts -O dtb -o /tmp/$DTB "$HERE/dts/meson-s4-s905w2-tanix_w2-lsb.dts"
if ! cmp -s /tmp/$DTB /boot/dtb/amlogic/$DTB; then
    cp /tmp/$DTB /boot/dtb/amlogic/$DTB
    need_reboot "nouveau DTB"
fi
if ! grep -q "^FDT=/dtb/amlogic/$DTB" /boot/uEnv.txt; then
    cp /boot/uEnv.txt "/boot/uEnv.txt.bak-$(date +%Y%m%d-%H%M)"
    sed -i "s#^FDT=.*#FDT=/dtb/amlogic/$DTB#" /boot/uEnv.txt
    need_reboot "uEnv.txt pointe vers le DTB maison"
fi
# Pilote S/PDIF corrigé (compatible "amlogic,s4-spdifout" du DTB) : le pilote
# d'origine place le masque des canaux au mauvais endroit sur S4 -> optique
# muette. Module compilé avec le noyau (noyau/compiler.sh).
# Pilote HDMI-CEC du S4 (ao-cec-s4, compatible "amlogic,meson-s4-ao-cec").
for KO in snd-soc-meson-axg-spdifout.ko ao-cec-s4.ko; do
    # Noyaux maison : ces deux modules sont déjà dans leur archive (étape 12)
    case $KVER in *-LSB-*) break ;; esac
    if [ -f "$HERE/kmod/$KVER/$KO" ]; then
        if ! cmp -s "$HERE/kmod/$KVER/$KO" "/lib/modules/$KVER/updates/$KO"; then
            install -D -m 0644 "$HERE/kmod/$KVER/$KO" "/lib/modules/$KVER/updates/$KO"
            depmod -a "$KVER"
            need_reboot "module $KO"
        fi
    else
        printf '\033[1;33mATTENTION : pas de %s pour le noyau %s\n' "$KO" "$KVER"
        printf '(optique muette ou pas de CEC) : poser le noyau LSB.\033[0m\n'
    fi
done

# ---------------------------------------------------------------------------
log "2b. Paramètres noyau (temps réel, préemption, USB au réveil)"
# rt_group_sched=0 : avec CONFIG_RT_GROUP_SCHED=y et cgroup v2, aucun service
#   systemd ne peut passer en SCHED_FIFO (Squeezelite -p restait sans effet).
# preempt=full : préemption complète (noyau PREEMPT_DYNAMIC, défaut voluntary).
# xhci_hcd.quirks=0x80 (RESET_ON_RESUME) : le contrôleur USB perd son état en
#   veille profonde ; Linux le réinitialise au réveil sans tenter de le restaurer.
# 8250.nr_uarts=0 : ce pilote de PC, inutile ici, prenait ttyS0 au port série de la puce.
for param in rt_group_sched=0 preempt=full xhci_hcd.quirks=0x80 8250.nr_uarts=0; do
    if ! grep -q "^APPEND=.* ${param%%=*}=" /boot/uEnv.txt; then
        cp /boot/uEnv.txt "/boot/uEnv.txt.bak-$(date +%Y%m%d-%H%M%S)"
        sed -i "/^APPEND=/ s#\$# $param#" /boot/uEnv.txt
        need_reboot "paramètre noyau $param"
    fi
done

# ---------------------------------------------------------------------------
log "3. EDID forcé pour le son (sinon mode DVI sans audio avec le noyau d'Ophub)"
mkdir -p /lib/firmware/edid
CHANGED=0
for ch in 2 8; do
    python3 "$HERE/tools/make_edid.py" /tmp/lsb-${ch}ch.bin --channels $ch >/dev/null
    cmp -s /tmp/lsb-${ch}ch.bin /lib/firmware/edid/lsb-${ch}ch.bin || {
        cp /tmp/lsb-${ch}ch.bin /lib/firmware/edid/; CHANGED=1; }
done
if ! grep -q 'drm.edid_firmware=' /boot/uEnv.txt; then
    cp /boot/uEnv.txt "/boot/uEnv.txt.bak-$(date +%Y%m%d-%H%M)"
    sed -i '/^APPEND=/ s#$# drm.edid_firmware=HDMI-A-1:edid/lsb-2ch.bin#' /boot/uEnv.txt
    CHANGED=1
fi
# Image : l'initramfs livré avec le noyau contient déjà cet EDID (comparé par fabriquer-image.sh)
[ -z "$IMAGE" ] || CHANGED=0
if [ $CHANGED = 1 ] || [ "$(lsinitramfs "/boot/initrd.img-$KVER" | grep -c 'edid/lsb-2ch.bin')" = 0 ]; then
    echo "Régénération de l'initramfs (xz, lent sur ce CPU)…"
    mkinitramfs -c xz -o /tmp/initrd.new "$KVER"
    cp /tmp/initrd.new "/boot/initrd.img-$KVER"
    if [ "$KVER" != "${KVER#*-LSB-}" ]; then
        # Pas de 99-uboot ici : il remplacerait /boot/uInitrd, celui du noyau de secours
        mkimage -A arm64 -O linux -T ramdisk -C gzip -n uInitrd -d /tmp/initrd.new /tmp/uInitrd.new >/dev/null
        cp /tmp/uInitrd.new "/boot/uInitrd-LSB-${KVER#*-LSB-}"
        rm -f /tmp/uInitrd.new
    else
        [ -f "/boot/uInitrd-$KVER.bak" ] || cp -a "/boot/uInitrd-$KVER" "/boot/uInitrd-$KVER.bak"
        sh /etc/initramfs/post-update.d/99-uboot "$KVER"
    fi
    need_reboot "EDID dans l'initramfs"
fi

# ---------------------------------------------------------------------------
log "4. Routage audio (lsb-audio.service : jack, HDMI, optique)"
install -m 0755 "$HERE/rootfs/usr/local/sbin/lsb-audio.sh" /usr/local/sbin/
install -D -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-dummy-volume.py" /usr/local/lib/lsb/lsb-dummy-volume.py
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-audio.service" /etc/systemd/system/
# Remplace le service Ophub x98mini-audio (même routage, sans l'optique)
fix_wants x98mini-audio.service
systemctl disable --now x98mini-audio.service >/dev/null 2>&1 || true
rm -f /etc/systemd/system/x98mini-audio.service /usr/local/sbin/x98mini-audio.sh
systemctl daemon-reload
systemctl enable lsb-audio.service >/dev/null
systemctl restart lsb-audio.service
# Box neuve : la carte son ne s'appelle LSB qu'une fois démarrée sur le DTB maison. D'ici là,
# les sorties sont préparées mais pas lancées, et LMS ne les connaît pas encore.
SON=1
[ -e /proc/asound/LSB ] || { SON=0; need_reboot "carte son LSB"; }

# ---------------------------------------------------------------------------
log "5. Wi-Fi + Bluetooth (Amlogic W1 / W155S1)"
fix_wants w1-wireless.service
if [ -f /etc/systemd/system/w1-wireless.service ]; then
    systemctl daemon-reload
    systemctl enable --now w1-wireless.service >/dev/null
    systemctl enable --now bluetooth.service >/dev/null 2>&1 || true
else
    echo "w1-wireless.service absent (image non Ophub ?) : ignoré"
fi

# ---------------------------------------------------------------------------
if [ $ROLE = complete ]; then       # étapes 6 et 7 : pas sur un lecteur seul
log "6. Lyrion Music Server (LMS)"
if ! dpkg -s lyrionmusicserver >/dev/null 2>&1; then
    URL=$(curl -fsSL https://lms-community.github.io/lms-server-repository/servers.json |
          python3 -c 'import json,sys; print(json.load(sys.stdin)["latest"]["debarm"]["url"])')
    echo "Téléchargement : $URL"
    curl -fsSL -o /tmp/lms.deb "$URL"
    apt-get install -y -qq /tmp/lms.deb >/dev/null
    rm -f /tmp/lms.deb
fi
systemctl enable --now lyrionmusicserver.service >/dev/null 2>&1

# Partage NAS (SMB, lecture seule) : monté à la demande par systemd (automount),
# ne bloque pas le démarrage si le NAS est éteint ou le réseau absent.
# x-systemd.before : à l'arrêt, LMS est arrêté avant le démontage ; sinon un morceau
# en cours de lecture bloquait le redémarrage 180 s (NAS injoignable, Wi-Fi coupé).
# mount.d/lsb.conf : réessaie sans limite si le NAS n'est pas joignable au démarrage.
# Réglages dans /etc/default/lsb-nas ; identifiants hors dépôt (NAS_CRED).
[ -f /etc/default/lsb-nas ] || install -m 0644 "$HERE/rootfs/etc/default/lsb-nas" /etc/default/
. /etc/default/lsb-nas
install -D -m 0644 "$HERE/rootfs/etc/systemd/system/media-nas-musique.mount.d/lsb.conf" /etc/systemd/system/media-nas-musique.mount.d/lsb.conf
NAS_DIR=/media/nas/musique
MEDIADIRS="/media/usb /srv/music"
sed -i '/# lsb-nas$/d' /etc/fstab
if [ -n "$NAS_SHARE" ] && [ -f "$NAS_CRED" ]; then
    chmod 600 "$NAS_CRED"
    mkdir -p "$NAS_DIR"
    echo "$NAS_SHARE $NAS_DIR cifs ro,vers=$NAS_VERS,credentials=$NAS_CRED,iocharset=utf8,uid=0,gid=0,file_mode=0444,dir_mode=0555,noperm,soft,_netdev,nofail,x-systemd.automount,x-systemd.mount-timeout=20,x-systemd.before=lyrionmusicserver.service 0 0 # lsb-nas" >> /etc/fstab
    MEDIADIRS="$MEDIADIRS $NAS_DIR"
else
    echo "NAS : pas d'identifiants ($NAS_CRED), partage non monté"
fi
systemctl daemon-reload
systemctl restart remote-fs.target

# Dossiers de musique : clés USB (/media/usb), stockage local (/srv/music), NAS
mkdir -p /media/usb /srv/music /srv/playlists
chown squeezeboxserver /srv/playlists
PREFS=/var/lib/squeezeboxserver/prefs/server.prefs
for i in $(seq 1 60); do [ -f "$PREFS" ] && break; sleep 2; done
if ! python3 -c "import yaml,sys; p=yaml.safe_load(open('$PREFS')); sys.exit(p.get('mediadirs')!=sys.argv[1].split() or p.get('playlistdir')!='/srv/playlists')" "$MEDIADIRS"; then
    systemctl stop lyrionmusicserver
    python3 - "$PREFS" $MEDIADIRS <<'PYEOF'
import re, sys
f = sys.argv[1]; s = open(f).read()
dirs = "".join("- %s\n" % d for d in sys.argv[2:])
s = re.sub(r"(?m)^mediadirs:.*\n(?:- .*\n)*", "mediadirs:\n" + dirs, s)
s = re.sub(r"(?m)^playlistdir:.*$", "playlistdir: /srv/playlists", s)
open(f, 'w').write(s)
PYEOF
    systemctl start lyrionmusicserver
fi

# Plugins LMS : téléchargés depuis le dépôt officiel (extensions.xml),
# SHA-1 vérifié, décompressés dans InstalledPlugins. Ajouter un nom ici suffit.
# Ils sont aussi inscrits dans extensions.prefs (liste « plugin ») : le gestionnaire
# de plugins de LMS supprime tout plugin qui n'y est pas dès qu'on installe ou retire
# un plugin depuis son interface (le 2026-12-20, l'installation d'Ultralight a ainsi
# effacé Radio Paradise, Radio France, RadioBrowser, Archive et YouTube).
LMS_PLUGINS="MaterialSkin UltralightSkin MusicArtistInfo RadioParadise RadioFrance RadioBrowser ArchiveLMA ArchiveOrg YouTube"
PLUG=/var/lib/squeezeboxserver/cache/InstalledPlugins/Plugins
EXT=/var/lib/squeezeboxserver/prefs/plugin/extensions.prefs
MISSING=""
for p in $LMS_PLUGINS; do [ -f "$PLUG/$p/install.xml" ] || MISSING="$MISSING $p"; done
UNLISTED=""
for p in $LMS_PLUGINS; do grep -q "^  $p: 1$" "$EXT" 2>/dev/null || UNLISTED="$UNLISTED $p"; done
if [ -n "$MISSING$UNLISTED" ]; then
    systemctl stop lyrionmusicserver
fi
if [ -n "$UNLISTED" ]; then
    python3 - "$EXT" $LMS_PLUGINS <<'PYEOF'
import os, re, sys
f, names = sys.argv[1], sys.argv[2:]
s = open(f).read() if os.path.exists(f) else "---\n_version: 4\nauto: 0\nrepos: []\nuseUnsupported: 0\n"
m = re.search(r"(?m)^plugin:\n((?:  .*\n)*)", s)
have = dict(re.findall(r"(?m)^  (\S+): (\S+)$", m.group(1))) if m else {}
for n in names:
    have[n] = "1"
block = "plugin:\n" + "".join(f"  {k}: {v}\n" for k, v in sorted(have.items()))
s = s.replace(m.group(0), block) if m else s.rstrip("\n") + "\n" + block
open(f, "w").write(s)
PYEOF
    chown squeezeboxserver:"$(id -gn squeezeboxserver)" "$EXT"
    echo "Plugins inscrits dans extensions.prefs :$UNLISTED"
fi
if [ -n "$MISSING" ]; then
    curl -fsSL -o /tmp/ext.xml https://lms-community.github.io/lms-plugin-repository/extensions.xml
    python3 - "$PLUG" $MISSING <<'PYEOF'
import sys, hashlib, os, shutil, subprocess, zipfile, xml.etree.ElementTree as ET
def telecharger(url, sha, f='/tmp/plugin.zip'):
    # serveur qui coupe ou qui traîne : reprise là où ça s'est arrêté, 8 fois au plus
    if os.path.exists(f): os.remove(f)
    for essai in range(8):
        r = subprocess.run(['curl', '-fsSL', '-C', '-', '--connect-timeout', '20', '--speed-limit', '100000',
                            '--speed-time', '15', '-o', f, url]).returncode
        if os.path.exists(f):
            with open(f, 'rb') as d:
                if hashlib.file_digest(d, 'sha1').hexdigest() == sha: return f
            if r == 0: os.remove(f)      # complet mais faux : on repart de zéro
        print(f'téléchargement à reprendre ({essai + 1}, curl {r})', flush=True)
    sys.exit(f'téléchargement impossible : {url}')
dest, names = sys.argv[1], sys.argv[2:]
repo = {p.get('name'): p for p in ET.parse('/tmp/ext.xml').getroot().iter('plugin')}
for name in names:
    p = repo[name]
    z = zipfile.ZipFile(telecharger(p.get('url'), p.get('sha')))
    target = os.path.join(dest, name)
    shutil.rmtree(target, ignore_errors=True)
    # Certains zips ont un dossier racine unique : on le retire
    roots = {n.split('/')[0] for n in z.namelist()}
    strip = len(roots) == 1 and f"{next(iter(roots))}/install.xml" in z.namelist()
    for info in z.infolist():
        rel = info.filename.split('/', 1)[1] if strip else info.filename
        if not rel or rel.endswith('/'):
            continue
        out = os.path.join(target, rel)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'wb') as f:
            f.write(z.read(info))
    print(f'Plugin {name} {p.get("version")} installé', flush=True)
PYEOF
    rm -f /tmp/plugin.zip
    chown -R squeezeboxserver:"$(id -gn squeezeboxserver)" /var/lib/squeezeboxserver/cache/InstalledPlugins
fi
if [ -n "$MISSING$UNLISTED" ]; then
    systemctl start lyrionmusicserver
fi
# Garde de la bibliothèque : NAS injoignable = fiches gardées (sinon LMS les efface).
# Hors d'InstalledPlugins : le gestionnaire de plugins de LMS n'y touche pas.
GARDE=/var/lib/squeezeboxserver/Plugins/LSBGarde
if ! diff -rq "$HERE/rootfs$GARDE" "$GARDE" >/dev/null 2>&1; then
    rm -rf "$GARDE"
    cp -r "$HERE/rootfs$GARDE" "$GARDE"
    systemctl restart lyrionmusicserver
fi
# Nom annoncé sur le réseau (découverte UDP 3483 : Home Assistant, applis)
LMS_NAME="LOSSLESS SOUND BOX"
for i in $(seq 1 60); do curl -s -m 2 -o /dev/null http://127.0.0.1:9000/ && break; sleep 2; done
curl -s -m 5 -H 'Content-Type: application/json' \
     -d "{\"id\":1,\"method\":\"slim.request\",\"params\":[\"\",[\"pref\",\"libraryname\",\"$LMS_NAME\"]]}" \
     http://127.0.0.1:9000/jsonrpc.js >/dev/null || true
# Corbeille du NAS Buffalo : sans ce réglage, LMS indexe les fichiers supprimés.
curl -s -m 5 -H 'Content-Type: application/json' \
     -d '{"id":1,"method":"slim.request","params":["",["pref","ignoreDirRE","^trashbox$"]]}' \
     http://127.0.0.1:9000/jsonrpc.js >/dev/null || true
# Photos d'artistes (plugin MusicArtistInfo) : sans ce dossier, LMS ne les télécharge
# pas à l'analyse et les demande toutes à la fois à l'affichage (erreurs 429).
install -d -o squeezeboxserver -g nogroup -m 755 /var/lib/squeezeboxserver/artistes
curl -s -m 5 -H 'Content-Type: application/json' \
     -d '{"id":1,"method":"slim.request","params":["",["pref","plugin.musicartistinfo:artistImageFolder","/var/lib/squeezeboxserver/artistes"]]}' \
     http://127.0.0.1:9000/jsonrpc.js >/dev/null || true
# ArchiveOrg : sans collection, son menu est vide. Live Music Archive (etree),
# netlabels et musique générale ; seulement si l'utilisateur n'a rien choisi.
# is_app: 1 = rangé dans « Mes applis » (à côté d'Archive.org Browser) au lieu
# d'être noyé dans le menu Radio parmi les catégories TuneIn.
AO=/var/lib/squeezeboxserver/prefs/plugin/archiveorg.prefs
if [ -f "$AO" ] && grep -q '^collections: \[\]$' "$AO"; then
    systemctl stop lyrionmusicserver
    sed -i 's/^collections: \[\]$/collections:\n- name: Live Music Archive\n  value: etree\n- name: Netlabels\n  value: netlabels\n- name: Music, Arts \& Culture\n  value: audio_music/; s/^is_app: 0$/is_app: 1/' "$AO"
    systemctl start lyrionmusicserver
fi
# Pochettes d'avance, après chaque analyse de la musique
install -D -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-pochettes.py" /usr/local/lib/lsb/lsb-pochettes.py
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-pochettes.service" \
    "$HERE/rootfs/etc/systemd/system/lsb-pochettes.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now lsb-pochettes.timer >/dev/null 2>&1

# ---------------------------------------------------------------------------
log "7. Montage automatique des clés USB (lecture seule) + rescan LMS"
install -m 0755 "$HERE/rootfs/usr/local/sbin/lsb-usb-mount.sh" /usr/local/sbin/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-usb-mount@.service" /etc/systemd/system/
install -m 0644 "$HERE/rootfs/etc/udev/rules.d/90-lsb-usb-mount.rules" /etc/udev/rules.d/
systemctl daemon-reload
udevadm control --reload
udevadm trigger --action=add --subsystem-match=block
fi

# ---------------------------------------------------------------------------
log "8. Squeezelite : une instance par sortie"
# Instance par défaut du paquet (script SysV) : arrêtée et masquée
systemctl stop squeezelite.service 2>/dev/null || true
systemctl mask squeezelite.service >/dev/null 2>&1 || true
# Le paquet Debian ne crée pas d'utilisateur dédié
id squeezelite >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin squeezelite
usermod -aG audio squeezelite
install -m 0644 "$HERE/rootfs/etc/systemd/system/squeezelite@.service" /etc/systemd/system/
mkdir -p /etc/squeezelite
for f in "$HERE"/rootfs/etc/squeezelite/*.conf; do
    install -m 0644 "$f" /etc/squeezelite/
done
# Noms et adresses propres à cette box (sans effet sur une LSB complète)
install -m 0755 "$ROLE_BOX" /usr/local/sbin/
lsb-role
# Réglages propres à certaines enceintes USB (choisis par identifiant USB)
install -d /etc/squeezelite/usb.d
install -m 0644 "$HERE"/rootfs/etc/squeezelite/usb.d/*.conf /etc/squeezelite/usb.d/
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-usb-dac.py" /usr/local/lib/lsb/
rm -f /usr/local/lib/lsb/lsb-usb-dac.sh      # remplacé par lsb-usb-dac.py
# DAC USB : branchement à chaud (nom de carte fixe, service lancé par udev)
install -d /etc/systemd/system/squeezelite@usb.service.d
install -m 0644 "$HERE/rootfs/etc/systemd/system/squeezelite@usb.service.d/hotplug.conf" /etc/systemd/system/squeezelite@usb.service.d/
install -m 0644 "$HERE/rootfs/etc/udev/rules.d/90-lsb-usb-dac.rules" /etc/udev/rules.d/
systemctl daemon-reload
udevadm control --reload
for f in /etc/squeezelite/*.conf; do
    HOTPLUG=0
    n=$(basename "$f" .conf)
    . "$f"
    if [ "${ENABLED:-1}" = 1 ] && [ "$HOTPLUG" = 1 ]; then
        # Pas de « enable » : sans DAC, le démarrage attendrait 90 s
        systemctl unmask squeezelite@"$n".service >/dev/null 2>&1 || true
        systemctl disable squeezelite@"$n".service >/dev/null 2>&1 || true
        systemctl stop squeezelite@"$n".service
        udevadm trigger --action=change --subsystem-match=sound
        udevadm settle
        [ $SON = 0 ] || [ ! -e /dev/lsb_usb_dac ] || systemctl start squeezelite@"$n".service
    elif [ "${ENABLED:-1}" = 1 ]; then
        systemctl enable squeezelite@"$n".service >/dev/null 2>&1
        [ $SON = 0 ] || systemctl restart squeezelite@"$n".service
    else
        systemctl disable --now squeezelite@"$n".service 2>/dev/null || true
        # Sinon udev relancerait au branchement une sortie désactivée
        [ "$HOTPLUG" = 0 ] || systemctl mask squeezelite@"$n".service >/dev/null 2>&1 || true
    fi
    unset ENABLED
done

# Branchement/débranchement HDMI (ampli en veille, câble retiré) : Squeezelite
# HDMI reste bloqué et disparaît de LMS -> relancé automatiquement par udev
install -m 0755 "$HERE/rootfs/usr/local/sbin/lsb-hdmi-hotplug.sh" /usr/local/sbin/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-hdmi-hotplug.service" /etc/systemd/system/
install -m 0644 "$HERE/rootfs/etc/udev/rules.d/90-lsb-hdmi-hotplug.rules" /etc/udev/rules.d/
cat /sys/class/drm/card0-HDMI-A-1/status > /run/lsb-hdmi-hotplug.state 2>/dev/null || true
systemctl daemon-reload
udevadm control --reload

# HDMI-CEC (module ao-cec-s4) : allume l'ampli sur l'entrée de la box quand
# LSB HDMI joue, veille après inactivité, touches de télécommande -> LMS.
# Réglages : /etc/default/lsb-cec. lsb_edid.py : lit l'entrée de l'ampli dans son EDID
# lsb_cec.py : accès au CEC du noyau, partagé avec lsb-ir
install -m 0644 "$HERE/rootfs/usr/local/lib/lsb/lsb_cec.py" "$HERE/rootfs/usr/local/lib/lsb/lsb_edid.py" /usr/local/lib/lsb/
# réglages de la page Paramètres, lus par lsb-display et lsb-ir ; accès par mot de passe
install -m 0644 "$HERE/rootfs/usr/local/lib/lsb/lsb_settings.py" "$HERE/rootfs/usr/local/lib/lsb/lsb_admin.py" /usr/local/lib/lsb/
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-cec.py" /usr/local/lib/lsb/
[ -f /etc/default/lsb-cec ] || install -m 0644 "$HERE/rootfs/etc/default/lsb-cec" /etc/default/
lsb-role
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-cec.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-cec.service >/dev/null 2>&1
if [ -e /dev/cec0 ]; then systemctl restart lsb-cec.service
else echo "CEC : /dev/cec0 absent (redémarrer pour charger ao-cec-s4)"; fi

# Une seule sortie à la fois ; module partagé par lsb-bt, lsb-api et lsb-ir
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb_output.py" /usr/local/lib/lsb/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-output.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-output.service >/dev/null 2>&1
systemctl restart lsb-output.service

# Bluetooth : la box en enceinte (bluez-alsa -> HDMI). lsb-bt gère l'appairage
# (fermé par défaut, ouvert 3 min par lsb-bt-pair) et la bascule avec LMS.
apt-get install -y -qq --no-install-recommends bluez-alsa-utils python3-dbus python3-gi libasound2-plugins >/dev/null
# DAC USB sans 44,1 kHz : conversion de qualité (libasound2-plugins)
install -m 0644 "$HERE/rootfs/etc/asound.conf" /etc/asound.conf
for s in bluealsa bluealsa-aplay; do
    install -D -m 0644 "$HERE/rootfs/etc/systemd/system/$s.service.d/lsb.conf" "/etc/systemd/system/$s.service.d/lsb.conf"
done
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-bt.py" /usr/local/lib/lsb/
install -m 0755 "$HERE/rootfs/usr/local/sbin/lsb-bt-pair" /usr/local/sbin/
[ -f /etc/default/lsb-bt ] || install -m 0644 "$HERE/rootfs/etc/default/lsb-bt" /etc/default/
lsb-role
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-bt.service" /etc/systemd/system/
# Classe « enceinte » : sans elle, l'Echo peut ignorer la box
sed -i 's/^#\?Class *=.*/Class = 0x240414/' /etc/bluetooth/main.conf
# Radio allumée par lsb-bt seulement : sinon bluetoothd l'allume au démarrage pendant
# que lsb-bt la règle, et répond « Busy »
sed -i 's/^#\?AutoEnable *=.*/AutoEnable=false/' /etc/bluetooth/main.conf
systemctl daemon-reload
systemctl enable bluealsa.service bluealsa-aplay.service lsb-bt.service >/dev/null 2>&1
systemctl restart bluetooth.service
[ $SON = 0 ] || systemctl restart bluealsa.service bluealsa-aplay.service lsb-bt.service

# API de réglages pour l'écran de façade (port 9080), protégée par une clé
# propre à la box ; la copier dans l'écran : facade/get-box-key.sh
install -d -m 0700 /etc/lsb
[ -s /etc/lsb/api.key ] || (umask 077; python3 -c 'import secrets; print(secrets.token_hex(24))' > /etc/lsb/api.key)
# python3-pil : logos des radios convertis en JPEG pour l'écran
apt-get install -y -qq --no-install-recommends python3-pil >/dev/null
# réseau, nom et NAS : service à part, lsb-api n'a pas ces droits
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-config.py" "$HERE/rootfs/usr/local/lib/lsb/lsb-maj.py" /usr/local/lib/lsb/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-config.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-config.service >/dev/null 2>&1
systemctl restart lsb-config.service
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-api.py" /usr/local/lib/lsb/
install -m 0644 "$HERE/rootfs/usr/local/lib/lsb/lsb_clients.py" /usr/local/lib/lsb/
# Page web des téléphones : http://<box>/. Aussi en HTTPS (port 443, appli installable) :
# autorité et certificat faits par lsb-cert.sh, lancé avant lsb-api ; http://<box>:9080/
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-cert.sh" /usr/local/lib/lsb/
rm -rf /usr/local/share/lsb/web
install -d -m 0755 /usr/local/share/lsb
cp -r "$HERE/rootfs/usr/local/share/lsb/web" /usr/local/share/lsb/web
[ -f /etc/default/lsb-api ] || install -m 0644 "$HERE/rootfs/etc/default/lsb-api" /etc/default/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-api.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-api.service >/dev/null 2>&1
systemctl restart lsb-api.service

# Volume : jamais appliqué au son (bit-perfect). Lecteurs à DVC=1 (HDMI) : Squeezelite -V envoie le volume à un contrôle ALSA factice et
# lsb-cec pilote l'ampli ; curseur actif dans LMS. Autres (optique, jack) : volume
# fixe à 100 % (digitalVolumeControl=0). On ne force jamais le volume LMS :
# avec lsb-cec, ça enverrait l'ampli au plafond.
# Box neuve (SON=0) : lsb-volume.service le fera au premier démarrage.
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-volume.py" /usr/local/lib/lsb/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-volume.service" /etc/systemd/system/
systemctl daemon-reload
[ $SON = 1 ] || systemctl enable lsb-volume.service >/dev/null 2>&1
[ $SON = 0 ] || sleep 5
for f in /etc/squeezelite/*.conf; do
    [ $SON = 1 ] || break
    DVC=0
    . "$f"
    [ "${ENABLED:-1}" = 1 ] || continue
    for cmd in "[\"playerpref\",\"digitalVolumeControl\",\"$DVC\"]"; do
        curl -s -m 5 -H 'Content-Type: application/json' \
             -d "{\"id\":1,\"method\":\"slim.request\",\"params\":[\"$MAC\",$cmd]}" \
             "http://$LMS_HOST:9000/jsonrpc.js" >/dev/null || true
    done
    unset ENABLED
done

# ---------------------------------------------------------------------------
log "9. Afficheur de façade (FD650 sur GPIOD_6/7, lsb-display)"
# OpenVFD (Ophub) ne gère pas correctement cet afficheur : on le pilote nous-mêmes
printf 'blacklist openvfd\n' > /etc/modprobe.d/lsb-display.conf
mkdir -p /usr/local/lib/lsb
install -m 0644 "$HERE/rootfs/usr/local/lib/lsb/fd650.py" /usr/local/lib/lsb/
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-display.py" /usr/local/lib/lsb/
[ -f /etc/default/lsb-display ] || install -m 0644 "$HERE/rootfs/etc/default/lsb-display" /etc/default/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-display.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-display.service >/dev/null 2>&1
systemctl restart lsb-display.service

# Télécommande infrarouge (Tanix, NEC 0x4040) -> LMS ; messages en façade
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-ir.py" /usr/local/lib/lsb/
[ -f /etc/default/lsb-ir ] || install -m 0644 "$HERE/rootfs/etc/default/lsb-ir" /etc/default/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-ir.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-ir.service >/dev/null 2>&1
systemctl restart lsb-ir.service

# ---------------------------------------------------------------------------
log "10. Ancien garde-fou de démarrage : retiré s'il est là"
if [ -e /etc/systemd/system/lsb-bootguard.service ]; then
    systemctl disable --now lsb-bootguard.path lsb-bootguard.service >/dev/null 2>&1 || true
    rm -f /etc/systemd/system/lsb-bootguard.path /etc/systemd/system/lsb-bootguard.service /etc/systemd/system/lsb-bootguard-run.service \
        /usr/local/sbin/lsb-bootguard.sh /usr/local/lib/lsb/emmc_autoscript.cmd /usr/local/lib/lsb/meson-s4-s905w2-tx3-lsb.dtb
    systemctl daemon-reload
fi

# ---------------------------------------------------------------------------
log "11. Wi-Fi de première utilisation (point d'accès LSB-Setup + wifi.txt sur clé)"
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-netsetup.py" /usr/local/lib/lsb/
[ -f /etc/default/lsb-netsetup ] || install -m 0644 "$HERE/rootfs/etc/default/lsb-netsetup" /etc/default/
mkdir -p /etc/NetworkManager/dnsmasq-shared.d
install -m 0644 "$HERE/rootfs/etc/NetworkManager/dnsmasq-shared.d/lsb-captive.conf" /etc/NetworkManager/dnsmasq-shared.d/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-netsetup.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-netsetup.service >/dev/null 2>&1
systemctl restart lsb-netsetup.service
# Bouton du jack : 5 s = LSB-Setup, 15 s = mot de passe de départ
install -m 0755 "$HERE/rootfs/usr/local/lib/lsb/lsb-bouton.py" /usr/local/lib/lsb/
install -m 0644 "$HERE/rootfs/etc/systemd/system/lsb-bouton.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable lsb-bouton.service >/dev/null 2>&1
systemctl restart --no-block lsb-bouton.service

if [ -n "$IMAGE" ]; then log "Image prête"; exit 0; fi

# ---------------------------------------------------------------------------
log "12. Veille profonde (noyau maison, réveil télécommande / câble / Wi-Fi)"
# En dernier : un échec ici laisse la box complète, sur le noyau d'origine.
RC=0; sh "$HERE/veille/install-veille.sh" || RC=$?
case $RC in
    0) ;;
    10) need_reboot "veille (noyau $KVEILLE)" ;;
    *) printf '\033[1;33mATTENTION : veille non installée, le reste fonctionne.\033[0m\n' ;;
esac

log "Terminé"
IP=$(hostname -I | awk '{print $1}')
if [ $ROLE = complete ]; then echo "LMS : http://$IP:9000   (Material Skin : http://$IP:9000/material/)"
else echo "Lecteur « $LSB_NOM » ($IP), LMS : http://$LMS_HOST:9000/material/"; fi
systemctl --no-pager --plain list-units 'squeezelite@*' 'lyrionmusicserver*' 'lsb-*' | grep -E 'service'
if [ -n "$REBOOT" ]; then printf "\n\033[1;33m>>> Redémarrage nécessaire :%b\033[0m\n" "$REBOOT"; fi
