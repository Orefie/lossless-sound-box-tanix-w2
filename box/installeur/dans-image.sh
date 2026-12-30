#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# Lancé par fabriquer-image.sh DANS l'image (chroot ARM) : joue install.sh, puis efface
# tout ce qui doit être propre à chaque box.
set -euo pipefail
O=/run/outils; mkdir -p $O                          # /run n'est pas dans l'image
export PATH=$O:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LSB_IMAGE=1 DEBIAN_FRONTEND=noninteractive
# commandes qui régleraient le PC au lieu de la box : sans effet ici
for c in sysctl nmcli udevadm journalctl; do printf '#!/bin/sh\nexit 0\n' > $O/$c; done
# LMS doit tourner pour créer ses réglages : lancé à la main, le reste de systemctl est le vrai
cat > $O/systemctl <<'S'
#!/bin/bash
lance() {
    [ -x /usr/sbin/squeezeboxserver ] && ! kill -0 "$(cat /run/lms.pid 2>/dev/null)" 2>/dev/null || return 0
    install -d -o squeezeboxserver /var/log/squeezeboxserver
    setsid setpriv --reuid squeezeboxserver --regid nogroup --init-groups /usr/sbin/squeezeboxserver --quiet --charset utf8 \
        --prefsdir /var/lib/squeezeboxserver/prefs --logdir /var/log/squeezeboxserver --cachedir /var/lib/squeezeboxserver/cache \
        > /run/lms.log 2>&1 < /dev/null &
    echo $! > /run/lms.pid
}
arrete() {
    p=$(cat /run/lms.pid 2>/dev/null) || return 0
    kill "$p" 2>/dev/null; for i in $(seq 60); do kill -0 "$p" 2>/dev/null || break; sleep 1; done; rm -f /run/lms.pid
}
case "$* " in
    "start lyrionmusicserver"*) lance; exit ;;
    "stop lyrionmusicserver"*) arrete; exit ;;
    "restart lyrionmusicserver"*) arrete; lance; exit ;;
    "enable --now lyrionmusicserver"*) /usr/bin/systemctl enable lyrionmusicserver.service; lance; exit ;;
    start*|stop*|restart*|daemon-reload*) exit 0 ;;
esac
# image éteinte : activer ou désactiver, sans démarrer ni arrêter (--now y est refusé)
for a; do shift; [ "$a" = --now ] || set -- "$@" "$a"; done
exec /usr/bin/systemctl "$@"
S
chmod +x $O/*
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d; chmod +x /usr/sbin/policy-rc.d

sh /mnt/box/install.sh

echo "== Réglages communs de LMS"
P=/var/lib/squeezeboxserver/prefs/server.prefs
for r in '"wizardDone","1"' '"language","FR"'; do
    curl -sf -m 20 -H 'Content-Type: application/json' -d "{\"id\":1,\"method\":\"slim.request\",\"params\":[\"\",[\"pref\",$r]]}" http://127.0.0.1:9000/jsonrpc.js > /dev/null
done
systemctl stop lyrionmusicserver
echo "== Nettoyage : rien de propre à une box, rien de personnel"
sed -i -E '/^(_ts_)?(server_uuid|securitySecret|allowedHosts):/d' $P      # LMS les recrée au démarrage
rm -rf /var/log/squeezeboxserver/* /var/lib/squeezeboxserver/cache/*.db* /etc/lsb/api.key /etc/lsb/tls /var/lib/bluetooth/* /var/lib/lsb/*
rm -f /etc/ssh/ssh_host_* /boot/uEnv.txt.bak-* /usr/sbin/policy-rc.d /var/lib/systemd/random-seed /root/.bash_history
: > /etc/machine-id
sed -i -e 's#^NAS_SHARE=.*#NAS_SHARE=#' -e 's#^NAS_VERS=.*#NAS_VERS=3.0#' /etc/default/lsb-nas
apt-get purge -y -qq --autoremove device-tree-compiler > /dev/null      # n'a servi qu'à fabriquer le DTB
apt-get clean; rm -rf /var/lib/apt/lists/* /var/cache/man /tmp/* /var/tmp/*
find /var/log -type f -exec truncate -s 0 {} +
grep -E '^(wizardDone|language|playlistdir|libraryname):|^- /' $P
dpkg-query -W -f '${Package} ${Version}\n' lyrionmusicserver squeezelite bluez-alsa-utils
echo "$(dpkg-query -W | wc -l) paquets"
