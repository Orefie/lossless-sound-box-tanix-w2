#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — installe le système de la clé USB sur l'eMMC (Tanix W2, S905W2).
#   lsb-emmc.sh                 à blanc : contrôle tout et dit ce qui serait fait, sans rien écrire
#   lsb-emmc.sh --essai FICHIER toutes les étapes, sur un faux disque dans FICHIER
#   lsb-emmc.sh --effacer       EFFACE Android et installe pour de vrai
# Le bootloader n'est jamais écrit : sommes comparées avant et après.
set -euo pipefail
export LC_ALL=C
ICI=$(cd "$(dirname "$0")" && pwd)
CHOIX=/var/lib/lsb-installeur/choix.json
EMPREINTE=/var/lib/lsb-installeur/root.empreinte     # mot de passe de root, système seul
FAT_DEBUT=132 FAT_FIN=628 RACINE_DEBUT=629      # Mio ; U-Boot ne lit le FAT qu'au début de « data »
PART=4                                          # numéro de « data » pour U-Boot : mmc 1:4
MODE=${1:-blanc}
B=/mnt/lsb-boot R=/mnt/lsb-racine S=/mnt/lsb-source BOUCLE=

die() { echo "ERREUR : $*" >&2; exit 1; }
etape() { echo "ETAPE $1/6 $2"; }
fin() {
    sync
    for m in $B $R $S; do mountpoint -q $m && umount $m; done
    [ -z "$BOUCLE" ] || losetup -d "$BOUCLE"
}
case $MODE in
    blanc|--effacer) ;;
    --essai) FICHIER=${2:?fichier du faux disque}; [ ! -e "$FICHIER" ] || die "$FICHIER existe déjà" ;;
    *) die "option inconnue : $MODE" ;;
esac
exec 9> /run/lsb-emmc.lock; flock -n 9 || die "déjà en cours"

etape 1 "Contrôle de la box"
grep -q S905W2 /sys/devices/soc0/soc_id || die "ce n'est pas une S905W2"
EMMC=
for d in /sys/block/mmcblk*; do
    [ "$(cat $d/device/type 2>/dev/null)" = MMC ] && [[ $d != *boot* ]] || continue
    [ -z "$EMMC" ] || die "deux eMMC trouvées"
    EMMC=/dev/${d##*/}
done
[ -n "$EMMC" ] || die "eMMC introuvable"
TAILLE=$(blockdev --getsize64 $EMMC)
[ "$TAILLE" -gt 14000000000 ] || die "eMMC trop petite"
SOURCE=$(findmnt -no SOURCE /)
[ "$(cat "/sys/class/block/$(lsblk -no PKNAME "$SOURCE")/removable")" = 1 ] || die "le système ne tourne pas sur une clé"
! grep -q "^$EMMC" /proc/mounts || die "l'eMMC est utilisée"
for o in ampart sfdisk mkfs.vfat mkfs.ext4 rsync mkimage python3; do command -v $o > /dev/null || die "$o manque"; done
# choix de la page, dans l'ordre attendu par lsb-role ; NOM : le même, en nom de réseau
mapfile -t ROLE < <(python3 -c 'import json,sys
d = json.load(open(sys.argv[1]))
print(*(d[k] or "-" for k in ("role", "nom", "lsb", "sortie", "volume")), sep="\n")' $CHOIX)
[ ${#ROLE[@]} = 5 ] || die "choix de la page introuvables"
[ "${ROLE[0]}" != systeme ] || grep -q '^root:\$6\$' $EMPREINTE 2>/dev/null || die "mot de passe absent : refais tes choix"
NOM=$(tr 'A-Z ' 'a-z-' <<< "${ROLE[1]}" | tr -s - | sed 's/-$//')
echo "eMMC : $EMMC, $((TAILLE / 1048576)) Mio ; clé : $SOURCE ; nom : $NOM ; choix : ${ROLE[*]}"

# U-Boot doit déjà savoir lire le FAT : réglé par l'allumette, avec l'aml_autoscript de notre image
# (pas de grep -q : il coupe le tube dès qu'il trouve, et pipefail en fait un échec)
if dd if=$EMMC bs=1M skip=116 count=8 status=none | tr '\0' '\n' | grep -a "^start_emmc_autoscript=.*mmc 1:$PART " > /dev/null; then
    echo "U-Boot : cherchera l'eMMC en mmc 1:$PART"
elif [ "$MODE" = --effacer ]; then
    die "U-Boot ne cherche pas l'eMMC en mmc 1:$PART : redémarre sur la clé avec l'allumette"
else
    echo "ATTENTION : U-Boot ne cherche pas l'eMMC en mmc 1:$PART, l'installation serait refusée"
fi
ampart $EMMC --mode dclone data::-1:4 --dry-run > /dev/null 2>&1 || die "table Amlogic refusée par ampart"
if [ "$MODE" = blanc ]; then
    echo "Serait fait : table Amlogic réduite à 5 partitions, FAT à $FAT_DEBUT Mio, système à $RACINE_DEBUT Mio, copie de $(df --output=used -m / | tail -1) Mio."
    echo "A BLANC : rien n'a été écrit."; exit 0
fi

trap fin EXIT
DISQUE=$EMMC
if [ "$MODE" = --essai ]; then
    truncate -s "$TAILLE" "$FICHIER"
    dd if=$EMMC of="$FICHIER" bs=1M count=$FAT_DEBUT conv=notrunc status=none
    BOUCLE=$(losetup -fP --show "$FICHIER"); DISQUE=$BOUCLE
    echo "ESSAI sur $DISQUE : l'eMMC n'est pas touchée"
fi
# tout ce que la box a de vital, hors secteur 0 : bootloader de la zone utilisateur, boot0 et boot1
bootloader() { { dd if=$DISQUE bs=512 skip=1 count=8191 iflag=direct status=none; cat ${EMMC}boot0 ${EMMC}boot1; } | sha256sum; }
AVANT=$(bootloader)

etape 2 "Découpage du stockage"
# début de l'eMMC gardé sur la clé : table d'Android et environnement d'U-Boot
[ "$MODE" = --essai ] || dd if=$DISQUE bs=1M count=$FAT_DEBUT status=none | gzip -1 > /var/lib/lsb-installeur/emmc-avant.img.gz
sync
ampart $DISQUE --mode dclone data::-1:4 > /tmp/ampart.log 2>&1 || { tail -5 /tmp/ampart.log; die "ampart a échoué"; }
printf 'label: dos\nstart=%sMiB, size=%sMiB, type=c\nstart=%sMiB, type=83\n' $FAT_DEBUT $((FAT_FIN - FAT_DEBUT)) $RACINE_DEBUT |
    sfdisk --quiet --wipe never --wipe-partitions never $DISQUE
udevadm settle
P1=${DISQUE}p1 P2=${DISQUE}p2
[ -b $P1 ] && [ -b $P2 ] || die "partitions absentes"
DEBUT=$(( $(cat /sys/class/block/${P1##*/}/start) * 512 ))
VU=$(ampart $DISQUE --mode esnapshot 2>/dev/null | sed -n 1p | tr ' ' '\n' | grep -n . | awk -F: -v o=$DEBUT '$3 == o {print $1 - 1}')
[ "$VU" = $PART ] || die "le FAT n'est pas au début de la partition Amlogic $PART (trouvé : ${VU:-aucune})"
[ "$(bootloader)" = "$AVANT" ] || die "le bootloader a changé : ne redémarre pas, préviens l'atelier"

etape 3 "Formatage"
mkfs.vfat -F 32 -n BOOT_EMMC $P1 > /dev/null
mkfs.ext4 -q -F -m 1 -L ROOTFS_EMMC $P2
mkdir -p $B $R $S
mount $P1 $B; mount $P2 $R; mount --bind / $S      # sans /dev, /proc, /tmp... montés par-dessus

etape 4 "Copie du système"
rsync -rt --exclude 'System Volume Information' --exclude 'u-boot*' --exclude '*autoscript*' --exclude 'boot*.*' /boot/ $B/
rsync -aHAXx --numeric-ids --exclude /lost+found --exclude '/mnt/*' --exclude '/var/tmp/*' --exclude '/root/essai*' \
    --exclude /var/lib/lsb-installeur --exclude /usr/local/lib/lsb-installeur --exclude '/etc/systemd/system/lsb-installation.target*' \
    --exclude /etc/systemd/system/lsb-installeur.service --exclude /etc/systemd/system/lsb-emmc.service \
    --exclude /etc/systemd/system/getty@tty1.service --exclude /etc/systemd/system/default.target --exclude '/etc/ssh/ssh_host_*' --exclude /var/lib/systemd/random-seed $S/ $R/

etape 5 "Réglages"
UUID=$(blkid -s UUID -o value $P2)
sed -i -e "s#root=UUID=[^ ]*#root=UUID=$UUID#" -e 's# rootflags=data=writeback##g' $B/uEnv.txt
printf 'UUID=%s / ext4 defaults,noatime,errors=remount-ro 0 1\nLABEL=BOOT_EMMC /boot vfat defaults 0 2\ntmpfs /tmp tmpfs defaults,nosuid 0 0\n' "$UUID" > $R/etc/fstab
sed "s/@PART@/$PART/g" "$ICI/emmc_autoscript.cmd" > $B/emmc_autoscript.cmd
mkimage -C none -A arm -T script -d $B/emmc_autoscript.cmd $B/emmc_autoscript > /dev/null
echo "$NOM" > $R/etc/hostname
sed -i "s/^127\.0\.1\.1.*/127.0.1.1   $NOM/" $R/etc/hosts
install -D -m 600 $CHOIX $R/etc/lsb/installation.json
rm -f $R/root/.not_logged_in_yet $R/root/.no_rootfs_resize $R/etc/machine-id
systemd-machine-id-setup --root=$R > /dev/null 2>&1
ssh-keygen -A -f $R > /dev/null                    # clés propres à cette box
RACINE=$R sh $R/usr/local/sbin/lsb-role --creer "${ROLE[@]}" || die "choix non appliqués"
if [ "${ROLE[0]}" = systeme ]; then                # sans page web : SSH est le seul accès
    sed -i -e '/^APPEND=/ s# rt_group_sched=[^ ]*##g' -e '/^APPEND=/ s# preempt=[^ ]*##g' $B/uEnv.txt     # réglages audio de LSB
    chroot $R chpasswd -e < $EMPREINTE
    grep -q '^root:\$6\$' $R/etc/shadow || die "mot de passe non posé"
    printf 'PermitRootLogin yes\nPasswordAuthentication yes\n' > $R/etc/ssh/sshd_config.d/00-lsb.conf
fi

etape 6 "Vérification de la copie"
sync; echo 3 > /proc/sys/vm/drop_caches             # relire le disque, pas la mémoire
ECARTS=$(rsync -rlcni --delete --exclude /local/lib/lsb-installeur $S/usr/ $R/usr/
         for f in $(sed -n 's#^\(LINUX\|INITRD\)=/##p' /boot/uEnv.txt) dtb; do rsync -rcni /boot/$f $B/; done)
[ -z "$ECARTS" ] || { head <<< "$ECARTS"; die "la copie diffère de la clé"; }
grep -q "root=UUID=$UUID " $B/uEnv.txt || die "uEnv.txt mal réglé"
[ -f "$B$(sed -n 's/^FDT=//p' $B/uEnv.txt)" ] || die "fichier matériel (FDT) absent"
[ "$(systemctl --root=$R get-default)" != lsb-installation.target ] || die "la box démarrerait sur l'installateur"
umount $B $R $S
fsck.fat -n $P1 > /dev/null || die "FAT abîmé"
e2fsck -fn $P2 > /dev/null 2>&1 || die "système de fichiers abîmé"
[ "$(bootloader)" = "$AVANT" ] || die "le bootloader a changé : ne redémarre pas, préviens l'atelier"
rm -f $EMPREINTE
echo "FINI : bootloader intact, copie vérifiée."
