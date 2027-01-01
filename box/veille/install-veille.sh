#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — veille profonde : noyau maison, modules, réveil réseau.
# Lancé par install.sh (étape 12). Idempotent : ne réécrit que ce qui diffère.
#
# Le noyau d'Ophub (zImage, uInitrd, ses modules), s'il est là, n'est pas touché.
# uEnv.txt ne bascule qu'en dernier, une fois les fichiers relus et vérifiés.
# Le bootloader n'est jamais écrit (lsb-bl30 ne touche que la RAM du BL30).
#
# RACINE=/dossier : installe dans un dossier (essai), sans toucher au système.
# Code retour : 0 = rien à faire de plus, 10 = redémarrage nécessaire, 1 = échec.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOTFS=$HERE/../rootfs
R=${RACINE:-}
V=LSB-1.4
K=6.18.71-$V
ARCHIVE=$HERE/noyau-$K.tar.xz
ENV=$R/boot/uEnv.txt
MOD=$R/lib/modules
RET=0
die() { echo "Veille : $*" >&2; exit 1; }
# Copie seulement si différent ; code 0 = copié
pose() {
    if cmp -s "$ROOTFS$2" "$R$2"; then return 1; fi
    install -D -m "$1" "$ROOTFS$2" "$R$2"; echo "Installé : $2"
}
# Noyau, modules critiques, microprogrammes Wi-Fi et Bluetooth : exactement ceux qui ont été essayés.
# L'initramfs n'est pas comparé (install.sh peut le refaire si l'EDID change).
conforme() {
    [ -s "$R/boot/uInitrd-$V" ] && [ -s "$R/boot/initrd.img-$K" ] && [ -s "$MOD/$K/modules.dep" ] &&
    (cd "$R/" && sha256sum --status -c "$HERE/noyau.sha256" 2>/dev/null)
}

[ -f "$ENV" ] || die "$ENV absent"

# 1. Noyau et modules
if ! conforme; then
    [ -f "$ARCHIVE" ] || die "archive du noyau absente ($ARCHIVE), noyau actuel gardé"
    echo "Vérification de l'archive du noyau…"
    (cd "$HERE" && sha256sum --status -c archive.sha256) || die "archive du noyau abîmée, noyau actuel gardé"
    [ "$(df -Pm "$R/boot" | awk 'NR==2 {print $4}')" -ge 90 ] || die "moins de 90 Mo libres sur /boot"
    [ "$(df -Pm "$MOD" | awk 'NR==2 {print $4}')" -ge 450 ] || die "moins de 450 Mo libres pour les modules"
    echo "Installation du noyau $K…"
    N=$MOD/.lsbveille.new
    rm -rf "$N"; mkdir "$N"
    trap 'rm -rf "$N"' EXIT
    # Une seule lecture de l'archive ; /boot est en vfat : pas de propriétaires
    tar -xJf "$ARCHIVE" -C "$N" --no-same-owner
    for f in "$N"/boot/*; do cp "$f" "$R/boot/"; done
    rm -rf "${MOD:?}/$K"
    mv "$N/lib/modules/$K" "$MOD/$K"
    for f in w1_wifi_fw.bin w1_bt_fw_uart.bin; do install -D -m 0644 "$N/lib/firmware/aml/$f" "$R/lib/firmware/aml/$f"; done
    sync
    conforme || die "fichiers du noyau incorrects après copie, uEnv.txt non modifié"
    RET=10
fi

# 2. Réglages, scripts et service
if pose 0644 /etc/modprobe.d/lsb-veille.conf; then RET=10; fi
# Démarrage du Wi-Fi et du Bluetooth : choisit le pilote selon le noyau
if pose 0755 /usr/local/sbin/w1-wireless.sh; then RET=10; fi
rm -f "$R/etc/modules-load.d/lsb-ethclk.conf"   # chargé par lsb-veille, le temps de la veille
if pose 0755 /usr/local/sbin/lsb-bl30; then RET=10; fi
if pose 0644 /etc/systemd/system/lsb-bl30.service; then RET=10; fi
pose 0755 /usr/local/sbin/lsb-veille || true
if [ -z "$R" ]; then
    systemctl daemon-reload
    systemctl enable lsb-bl30.service >/dev/null 2>&1
    # Réveil par le câble : réglage gardé par NetworkManager, liaison non coupée
    nmcli -t -f UUID,TYPE con show | sed -n 's/:802-3-ethernet$//p' | while read -r u; do
        [ "$(nmcli -g 802-3-ethernet.wake-on-lan con show "$u")" = magic ] ||
            nmcli con mod "$u" 802-3-ethernet.wake-on-lan magic
    done
fi

# 3. Bascule de uEnv.txt, en dernier
if ! grep -qx "LINUX=/zImage-$V" "$ENV" || ! grep -qx "INITRD=/uInitrd-$V" "$ENV"; then
    cp "$ENV" "$ENV.bak-$(date +%Y%m%d-%H%M%S)"
    sed -e "s#^LINUX=.*#LINUX=/zImage-$V#" -e "s#^INITRD=.*#INITRD=/uInitrd-$V#" "$ENV" > "$ENV.new"
    [ "$(grep -cxE "LINUX=/zImage-$V|INITRD=/uInitrd-$V" "$ENV.new")" = 2 ] ||
        { rm -f "$ENV.new"; die "lignes LINUX/INITRD introuvables dans uEnv.txt, non modifié"; }
    mv "$ENV.new" "$ENV"
    sync
    echo "uEnv.txt : démarrage sur le noyau $K"
    RET=10
fi
[ $RET = 0 ] && echo "Veille : déjà en place, rien à changer"
exit $RET
