#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — montage automatique des clés/disques USB (lecture seule)
# Appelé par lsb-usb-mount@<kernel-name>.service (déclenché par udev).
#   lsb-usb-mount.sh add sdb1     -> /media/usb/<label> en lecture seule, puis rescan LMS
#   lsb-usb-mount.sh remove sdb1  -> démontage, puis rescan LMS
# Un fichier wifi.txt à la racine de la clé configure le Wi-Fi (lsb-netsetup).
ACTION=$1; DEV=/dev/$2; BASE=/media/usb
log() { logger -t lsb-usb "$*"; }

lms_rescan() {
    # Au démarrage, LMS n'est pas encore prêt : on attend (90 s max) qu'il réponde,
    # sans bloquer le montage (exécuté en arrière-plan).
    (
        for i in $(seq 1 45); do
            curl -s -m 3 -o /dev/null http://127.0.0.1:9000/ && break
            sleep 2
        done
        curl -s -m 5 -H 'Content-Type: application/json' \
             -d '{"id":1,"method":"slim.request","params":["",["rescan"]]}' \
             http://127.0.0.1:9000/jsonrpc.js >/dev/null 2>&1 || true
    ) &
}

case "$ACTION" in
add)
    # Ignore les partitions déjà montées (clé système BOOT/ROOTFS, eMMC…)
    findmnt -rn -S "$DEV" >/dev/null && exit 0
    eval "$(blkid -o export "$DEV")"
    [ -n "${TYPE:-}" ] || exit 0
    # Ignore une clé ou une carte système branchée (secours, installation)
    case "${LABEL:-}" in BOOT|ROOTFS|BOOT_EMMC|ROOTFS_EMMC) exit 0 ;; esac
    NAME=$(printf '%s' "${LABEL:-${UUID:-$2}}" | tr -c 'A-Za-z0-9._-' '_')
    MP="$BASE/$NAME"
    mkdir -p "$MP"
    case "$TYPE" in
        ntfs)       OPTS="-t ntfs3 -o ro,noatime,iocharset=utf8" ;;
        vfat)       OPTS="-t vfat -o ro,noatime,utf8,umask=022" ;;
        exfat)      OPTS="-t exfat -o ro,noatime,iocharset=utf8,umask=022" ;;
        ext2|ext3|ext4|xfs|btrfs) OPTS="-o ro,noatime" ;;
        *) log "$DEV : système de fichiers $TYPE non géré"; rmdir "$MP"; exit 0 ;;
    esac
    if mount $OPTS "$DEV" "$MP"; then
        log "$DEV ($TYPE) monté en lecture seule sur $MP"
        # Fichier wifi.txt à la racine : configuration du Wi-Fi (accepte aussi
        # « wifi.txt.txt », fréquent sous Windows qui masque les extensions)
        for f in "$MP"/[Ww][Ii][Ff][Ii].[Tt][Xx][Tt] "$MP"/[Ww][Ii][Ff][Ii].[Tt][Xx][Tt].[Tt][Xx][Tt]; do
            if [ -f "$f" ]; then
                log "$f trouvé : configuration du Wi-Fi"
                (python3 /usr/local/lib/lsb/lsb-netsetup.py --usb "$f" 2>&1 | logger -t lsb-wifi) &
                break
            fi
        done
        lms_rescan
    else
        log "échec du montage de $DEV"; rmdir "$MP"; exit 1
    fi
    ;;
remove)
    MP=$(findmnt -rn -o TARGET -S "$DEV" | grep "^$BASE/" | head -1)
    [ -n "$MP" ] || exit 0
    umount -l "$MP" && rmdir "$MP" 2>/dev/null
    log "$DEV démonté de $MP"
    lms_rescan
    ;;
esac
exit 0
