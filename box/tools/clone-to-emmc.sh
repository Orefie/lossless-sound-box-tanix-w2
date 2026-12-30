#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — clone le système en cours (clé USB/SD) vers l'eMMC.
#
# Ne touche NI à la table de partitions NI au bootloader : le U-Boot Amlogic
# (BL2/BL2E) est dans mmcblk1boot0/boot1, et l'eMMC doit déjà contenir
# BOOT_EMMC (vfat) + ROOTFS_EMMC (ext4), créées par armbian-install.
# Copie /boot et / avec rsync, puis corrige uEnv.txt et fstab.
set -eu
EMMC=/dev/mmcblk1
P1=${EMMC}p1; P2=${EMMC}p2
MB=/mnt/emmc-boot; MR=/mnt/emmc-root
die() { echo "ERREUR : $*" >&2; exit 1; }

case "$(findmnt -no SOURCE /)" in $EMMC*) die "le système tourne déjà sur l'eMMC" ;; esac
[ "$(blkid -s LABEL -o value $P1)" = BOOT_EMMC ]   || die "$P1 n'est pas BOOT_EMMC"
[ "$(blkid -s LABEL -o value $P2)" = ROOTFS_EMMC ] || die "$P2 n'est pas ROOTFS_EMMC"
# Le U-Boot Amlogic d'origine (S4) IGNORE le MBR Linux : il ne lit que la
# table Amlogic (ept), et « mmc 1 » désigne sa partition 1 (reserved). Même
# après armbian-install + ampart (ept = reserved, cache, env, data@132M), le
# FAT d'Ophub à 117 Mo est invisible. BOOT_EMMC doit donc commencer EXACTEMENT
# au début d'une partition Amlogic, lue en « mmc 1:N » (N en hexadécimal).
# U-Boot écrit son environnement dans « env » (116 Mo) : rien de Linux avant.
# Préparation (après ampart) : parted -s /dev/mmcblk1 mkpart primary fat32 132MiB 628MiB
P1_OFF=$(( $(cat /sys/class/block/${P1#/dev/}/start) * 512 ))
EPT=$(ampart $EMMC --mode esnapshot 2>/dev/null | sed -n 1p | tr ' ' '\n' | grep -n .) || die "table Amlogic illisible"
HIT=$(echo "$EPT" | awk -F: -v o="$P1_OFF" '$3 == o {print; exit}')
[ -n "$HIT" ] || die "$P1 ($((P1_OFF / 1048576)) Mo) ne commence au début d'aucune partition Amlogic"
PART=$(printf %x $(( ${HIT%%:*} - 1 )))    # numéro U-Boot (bootloader = 0), en hexadécimal
ENV_END=$(echo "$EPT" | awk -F: '$2 == "env" {print $3 + $4}')
[ "$P1_OFF" -ge "${ENV_END:-0}" ] || die "$P1 chevauche la zone env d'U-Boot"
echo "BOOT_EMMC = partition Amlogic « $(echo "$HIT" | cut -d: -f2) »"
echo "U-Boot verra BOOT_EMMC en mmc 1:$PART"
for p in $P1 $P2; do findmnt -rn -S $p >/dev/null && umount $p; done

echo "== Vérification des systèmes de fichiers"
fsck.vfat -a $P1 >/dev/null || true
e2fsck -fy $P2 >/dev/null || [ $? -le 1 ] || die "e2fsck a échoué sur $P2"

mkdir -p $MB $MR
mount $P1 $MB
mount $P2 $MR
trap 'sync; umount $MB $MR 2>/dev/null || true' EXIT

echo "== Copie de /boot -> $P1"
rsync -rt --delete --modify-window=2 --exclude 'System Volume Information' /boot/ $MB/
# Jamais de U-Boot chaîné (u-boot.emmc/.ext = U-Boot S905X, fatal sur S905W2)
rm -f $MB/u-boot.emmc $MB/u-boot.ext
# emmc_autoscript maison (lecture en mmc 1:$PART)
HERE=$(cd "$(dirname "$0")/.." && pwd)
sed "s/@PART@/$PART/g" "$HERE/boot/emmc_autoscript.cmd" > $MB/emmc_autoscript.cmd
mkimage -C none -A arm -T script -d $MB/emmc_autoscript.cmd $MB/emmc_autoscript >/dev/null

echo "== Copie de / -> $P2"
rsync -aHAXx --delete --numeric-ids \
    --exclude '/dev/*' --exclude '/proc/*' --exclude '/sys/*' --exclude '/run/*' \
    --exclude '/tmp/*' --exclude '/mnt/*' --exclude '/media/usb/*' \
    --exclude '/var/tmp/*' --exclude '/var/cache/apt/archives/*.deb' \
    --exclude '/lost+found' \
    / $MR/

echo "== Adaptation à l'eMMC"
UUID2=$(blkid -s UUID -o value $P2)
sed -i "s#root=UUID=[^ ]*#root=UUID=$UUID2#" $MB/uEnv.txt
sed -i -E "s#^UUID=[^[:space:]]+([[:space:]]+/[[:space:]])#UUID=$UUID2\1#" $MR/etc/fstab
sed -i -E "s#^LABEL=BOOT([[:space:]]+/boot[[:space:]])#LABEL=BOOT_EMMC\1#" $MR/etc/fstab

echo "== Résultat"
grep -o "root=UUID=[^ ]*" $MB/uEnv.txt
grep '^FDT=' $MB/uEnv.txt
grep -E '[[:space:]]/(boot)?[[:space:]]' $MR/etc/fstab
grep -c "mmc 1:$PART" $MB/emmc_autoscript.cmd | sed "s/^/emmc_autoscript : lectures en mmc 1:$PART = /"
echo "OK : éteindre, retirer la clé système, rallumer -> démarrage sur l'eMMC."
