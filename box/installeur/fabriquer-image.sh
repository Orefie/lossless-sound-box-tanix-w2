#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# Fabrique l'image complète de la clé d'installation, dans la WSL réservée à ça :
#   MSYS_NO_PATHCONV=1 wsl.exe -d lsb-image -- bash <projet>/box/installeur/fabriquer-image.sh [clé publique SSH, pour les essais]
# Départ : un Debian 13 minimal (paquets.txt). Ajoutés : notre noyau, nos pilotes, nos services, LMS
# et ses plugins, par install.sh lancé dans l'image ; puis l'installateur. Repris d'ailleurs (AUTEURS.md) :
# amlogic/ réglages radio de la puce W1 (téléchargés par micrologiciels/fabriquer.sh), ampart/ outil de partition, demarrage/ scripts lus par U-Boot.
# N'écrit que dans ~/image et images/.
set -euo pipefail
ICI=$(cd "$(dirname "$0")" && pwd); PROJET=$(cd "$ICI/../.." && pwd)
CLE=${1:-}
VERSION=1.4.1                          # de l'image ; le noyau a la sienne
NOYAU=LSB-1.4; NOYAU_K=6.18.71-$NOYAU
SORTIE=$PROJET/images/LOSSLESS-SOUND-BOX-$VERSION.img.xz; mkdir -p "$PROJET/images"
. /etc/os-release
[ "${WSL_DISTRO_NAME:-}" = lsb-image ] && [ "$(id -u)" = 0 ] || { echo "à lancer dans la WSL lsb-image" >&2; exit 1; }
# espace de montage à part : rien ne reste monté, même après une erreur
[ "${LSB_A_PART:-}" ] || exec env LSB_A_PART=1 unshare --mount --pid --fork --kill-child --propagation private bash "$0" "$@"
W=/root/image; mkdir -p $W; cd $W
R=/mnt/lsb-racine; mkdir -p $R          # ext4 garde ce chemin dans son en-tête : rien de personnel
BOUCLE=
trap '[ -z "$BOUCLE" ] || { cd /; sync; umount -R $R 2>/dev/null || true; losetup -d "$BOUCLE"; }' EXIT
dit() { printf '\n[%s] %s\n' "$(date +%T)" "$*"; }

dit "1. Debian 13 minimal"
(cd "$ICI" && sha256sum -c --quiet SOMMES.sha256)
LISTE=$(sed 's/#.*//' "$ICI/paquets.txt" | xargs | tr ' ' ',')
F=$PROJET/box/rootfs/etc
# gardé d'une fabrication à l'autre tant que la liste ne change pas, 7 jours au plus (mises à jour)
BASE=debian-$(echo "$LISTE" | cat - "$F/dpkg/dpkg.cfg.d/lsb" | sha256sum | cut -c1-12).tar
find . -maxdepth 1 -name 'debian-*.tar' \( ! -name "$BASE" -o -mtime +6 \) -delete
if [ ! -f "$BASE" ]; then
    mmdebstrap --quiet --architectures=arm64 --variant=minbase --include="$LISTE" --components=main \
        --aptopt="$F/apt/apt.conf.d/90lsb" --dpkgopt="$F/dpkg/dpkg.cfg.d/lsb" --keyring=/usr/share/keyrings \
        trixie neuf.tar "deb http://deb.debian.org/debian trixie main" "deb http://deb.debian.org/debian trixie-updates main" \
        "deb http://security.debian.org/debian-security trixie-security main"
    mv neuf.tar "$BASE"
fi
# disque de la clé : FAT pour U-Boot, puis le système
rm -f lsb.img; truncate -s 4000000000 lsb.img
printf 'label: dos\nstart=4MiB, size=511MiB, type=c\nstart=516MiB, type=83\n' | sfdisk --quiet lsb.img
BOUCLE=$(losetup -fP --show lsb.img)
mkfs.vfat -F 32 -n BOOT "${BOUCLE}p1" > /dev/null
mkfs.ext4 -q -m 1 -L ROOTFS "${BOUCLE}p2"
mount "${BOUCLE}p2" $R; tar -xpf "$BASE" --xattrs --xattrs-include='*' --numeric-owner -C $R
mount "${BOUCLE}p1" $R/boot
UUID=$(blkid -s UUID -o value "${BOUCLE}p2")
printf 'UUID=%s / ext4 defaults,noatime,errors=remount-ro 0 1\nLABEL=BOOT /boot vfat defaults 0 2\ntmpfs /tmp tmpfs defaults,nosuid 0 0\n' "$UUID" > $R/etc/fstab
# LINUX et INITRD : remplacés par install-veille.sh ; EDID et réglages du noyau : ajoutés par install.sh
printf 'LINUX=\nINITRD=\nFDT=\nAPPEND=root=UUID=%s rootwait rw rootfstype=ext4 console=tty0 no_console_suspend consoleblank=0 fsck.repair=yes net.ifnames=0 video=HDMI-A-1:1920x1080@60 pd_ignore_unused clk_ignore_unused\n' "$UUID" > $R/boot/uEnv.txt
mkdir -p $R/boot/dtb/amlogic $R/var/log/journal
install -m 755 "$ICI/ampart/ampart" $R/usr/bin/
install -D -m 644 -t $R/usr/lib/firmware/aml "$ICI"/amlogic/*
install -m 644 "$ICI"/demarrage/s905_autoscript "$ICI"/demarrage/s905_autoscript.cmd $R/boot/
# allumette : U-Boot doit chercher l'eMMC en mmc 1:4 (début de « data »), pas en mmc 1
sed "/^setenv start_emmc_autoscript /s/mmc 1 1020000/mmc 1:4 1020000/" "$ICI/demarrage/aml_autoscript.cmd" > $R/boot/aml_autoscript.cmd
mkimage -C none -A arm -T script -d $R/boot/aml_autoscript.cmd $R/boot/aml_autoscript > /dev/null
echo lsb-installation > $R/etc/hostname
# Identité. ID et VERSION_CODENAME restent ceux de Debian : apt et LMS les lisent. Détourné : base-files ne l'écrasera pas
NOM="LOSSLESS SOUND BOX $VERSION"
chroot $R dpkg-divert --quiet --local --rename --add /etc/os-release
sed -E "s/^PRETTY_NAME=.*/PRETTY_NAME=\"$NOM (Debian 13)\"/" $R/usr/lib/os-release > $R/etc/os-release
printf '%s, par Orefie (Debian 13) \\n \\l\n\n' "$NOM" > $R/etc/issue
printf '%s, par Orefie (Debian 13)\n' "$NOM" > $R/etc/issue.net
printf '\n  %s, par Orefie\n  Noyau %s, sur une base Debian 13.\n\n  Logiciels libres, fournis sans aucune garantie. Licences : /usr/share/doc/*/copyright\n\n' "$NOM" "$NOYAU_K" > $R/etc/motd
printf '127.0.0.1   localhost\n127.0.1.1   lsb-installation\n' > $R/etc/hosts

dit "2. Notre système : install.sh lancé dans l'image"
mount -t proc proc $R/proc; mount -t sysfs -o ro sysfs $R/sys
mount -t tmpfs tmpfs $R/run; mount -t tmpfs tmpfs $R/tmp
mount -t tmpfs -o mode=755 tmpfs $R/dev; mkdir $R/dev/pts $R/dev/shm
mount -t devpts -o newinstance,ptmxmode=0666,mode=620 devpts $R/dev/pts; ln -s pts/ptmx $R/dev/ptmx
for d in null zero full random urandom tty; do touch $R/dev/$d; mount --bind /dev/$d $R/dev/$d; done
ln -s /proc/self/fd $R/dev/fd; ln -s /proc/self/fd/0 $R/dev/stdin; ln -s /proc/self/fd/1 $R/dev/stdout; ln -s /proc/self/fd/2 $R/dev/stderr
rm -f $R/etc/resolv.conf; cat /etc/resolv.conf > $R/etc/resolv.conf
mkdir -p $R/mnt/box; mount --bind "$PROJET/box" $R/mnt/box; mount -o remount,bind,ro $R/mnt/box
cp "$ICI/dans-image.sh" $R/run/
env -i HOME=/root LANG=C.UTF-8 TERM=dumb PATH=/usr/sbin:/usr/bin:/sbin:/bin /usr/sbin/chroot $R /bin/bash /run/dans-image.sh
umount $R/mnt/box; rmdir $R/mnt/box
: > $R/etc/resolv.conf                             # écrit par NetworkManager sur la box
umount -R $R/dev; umount $R/tmp $R/run $R/sys $R/proc

dit "3. L'installateur"
L=$R/usr/local/lib/lsb-installeur; U=$R/etc/systemd/system
install -d $L
install -m 644 "$ICI/lsb-installeur.py" "$ICI/page.html" "$PROJET/box/rootfs/usr/local/lib/lsb/fd650.py" \
    "$ICI/lsb-emmc.sh" "$PROJET/box/boot/emmc_autoscript.cmd" $L/
install -m 644 "$ICI/lsb-installeur.service" "$ICI/lsb-emmc.service" "$ICI/lsb-installation.target" "$ICI/lsb-cles-ssh.service" $U/
# la clé démarre sur l'installateur, sans aucun service de la box ; lien non copié sur l'eMMC
ln -sf lsb-installation.target $U/default.target
systemctl --root=$R enable lsb-cles-ssh.service 2> /dev/null
# télé : les messages, sans invite de connexion
ln -sf /dev/null $U/getty@tty1.service
ln -sf /usr/share/zoneinfo/Europe/Paris $R/etc/localtime
# root n'a pas de mot de passe (la page Paramètres en pose un) : SSH par clé seulement
printf 'PasswordAuthentication no\nPermitRootLogin prohibit-password\n' > $R/etc/ssh/sshd_config.d/lsb.conf
[ -z "$CLE" ] || { install -d -m 700 $R/root/.ssh; install -m 600 "$CLE" $R/root/.ssh/authorized_keys; }

dit "4. Contrôles"
faux=0; verif() { if eval "$2"; then echo "ok   $1"; else echo "FAUX $1"; faux=1; fi; }
E=$R/boot/uEnv.txt
verif "démarre sur notre noyau" 'grep -qx "LINUX=/zImage-$NOYAU" $E && grep -qx "INITRD=/uInitrd-$NOYAU" $E && grep -q "root=UUID=$UUID " $E'
verif "noyau, modules et microprogramme conformes" '(cd $R && sha256sum --status -c "$PROJET/box/veille/noyau.sha256")'
verif "corrections du BL30 : celles de la recette" 'cmp "$PROJET/box/rootfs/usr/local/sbin/lsb-bl30" $R/usr/local/sbin/lsb-bl30 && python3 -I "$PROJET/box/bl30/generer.py" --verif'
verif "matériel : notre DTB" '[ -s "$R/boot$(sed -n "s/^FDT=//p" $E)" ] && grep -q "tanix_w2-lsb.dtb" $E'
verif "allumette : eMMC en mmc 1:4" 'grep -aq "fatload mmc 1:4 1020000 emmc_autoscript" $R/boot/aml_autoscript'
rm -rf initrd; chroot $R mkdir -p /run/i; chroot $R unmkinitramfs /boot/initrd.img-$NOYAU_K /run/i; mv $R/run/i initrd
verif "EDID de l'initramfs identique" 'cmp "$(find initrd -name lsb-2ch.bin | head -1)" $R/lib/firmware/edid/lsb-2ch.bin'
verif "outils de la copie présents" '(for c in ampart sfdisk mkfs.vfat fsck.fat mkfs.ext4 e2fsck rsync mkimage ssh-keygen lsblk findmnt flock lsinitramfs mkinitramfs amixer nmcli wpa_cli iptables dnsmasq chronyc; do chroot $R /bin/sh -c "command -v $c" > /dev/null || { echo "manque $c"; exit 1; }; done)'
# chaque contrôle s'arrête à la première erreur et la montre
modules_python() { chroot $R /usr/bin/python3 -c 'import dbus, dbus.service, dbus.mainloop.glib, gpiod, yaml, PIL.Image; from gi.repository import GLib'; }
bibliotheques() {
    local b sortie
    for b in squeezelite bluealsa bluealsa-aplay; do
        sortie=$(chroot $R /usr/bin/ldd "/usr/bin/$b" 2>&1) || { echo "$b : $sortie"; return 1; }
        ! grep "not found" <<< "$sortie" || return 1
    done
}
python_lisible() {
    local f
    for f in $R/usr/local/lib/lsb/*.py $R/usr/local/lib/lsb-installeur/*.py; do
        [ -f "$f" ] && python3 -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())' "$f" || { echo "$f"; return 1; }
    done
}
verif "modules Python présents" modules_python
verif "bibliothèques de squeezelite et du Bluetooth" bibliotheques
verif "programmes Python lisibles" python_lisible
verif "root sans mot de passe utilisable" 'grep -qE "^root:[*!]" $R/etc/shadow'
verif "rien d'Armbian ni d'Ophub dans les paquets" '! chroot $R dpkg-query -W | grep -iE "armbian|ophub|odroid"'
verif "EDID dans uEnv.txt et sur le disque" 'grep -q "drm.edid_firmware=HDMI-A-1:edid/lsb-2ch.bin" $E && [ -s $R/lib/firmware/edid/lsb-2ch.bin ]'
for s in lyrionmusicserver squeezelite@hdmi squeezelite@optique squeezelite@jack lsb-audio lsb-output lsb-cec lsb-bt lsb-api lsb-config lsb-display lsb-ir lsb-netsetup lsb-bouton lsb-bl30 lsb-volume w1-wireless bluetooth ssh; do
    verif "service $s activé" '[ "$(systemctl --root=$R is-enabled $s.service 2>/dev/null)" = enabled ]'
done
verif "câble : connexion lisible par NetworkManager, sans IPv6" 'f=$R/etc/NetworkManager/system-connections/lsb-cable.nmconnection; [ "$(stat -c "%a %u" $f)" = "600 0" ] && grep -A1 "^\[ipv6\]" $f | grep -qx method=disabled'
verif "Bluetooth : radio laissée à lsb-bt" 'grep -qx "AutoEnable=false" $R/etc/bluetooth/main.conf'
verif "clé : installateur au démarrage" '[ "$(systemctl --root=$R get-default)" = lsb-installation.target ]'
verif "clé SSH des essais : ${CLE:-aucune}" 'if [ -n "$CLE" ]; then cmp -s "$CLE" $R/root/.ssh/authorized_keys; else [ -z "$(ls -A $R/root/.ssh 2>/dev/null)" ]; fi'
verif "unités sans erreur" '! systemd-analyze verify --root=$R lsb-installation.target lsb-volume.service lsb-cles-ssh.service 2>&1 | grep -E "lsb-(install|volume|cles|emmc)"'
verif "pas de clé, d'identité ni d'identifiants" '[ -z "$(ls $R/etc/ssh/ssh_host_* $R/etc/lsb/* $R/etc/default/lsb-box $R/var/lib/lsb/* 2>/dev/null)" ] && [ ! -s $R/etc/machine-id ]'
verif "noyau sans le nom du PC" 'grep -aq "(lsb@lsb)" $R/boot/zImage-LSB-1.4'
verif "licence des polices" '[ -s $R/usr/local/share/lsb/web/fonts/OFL.txt ]'
verif "réglages de Lyrion sans l'adresse du PC" '! grep -q "^allowedHosts:" $R/var/lib/squeezeboxserver/prefs/server.prefs'
verif "convertisseur de cadence de qualité" 'grep -q samplerate_medium $R/etc/asound.conf && [ -f $R/usr/lib/aarch64-linux-gnu/alsa-lib/libasound_module_rate_samplerate_medium.so ]'
verif "base des pays Wi-Fi signée par Linux" '[ "$(readlink $R/etc/alternatives/regulatory.db)" = /lib/firmware/regulatory.db-upstream ]'
verif "identité : LOSSLESS SOUND BOX, base Debian" 'grep -q "^PRETTY_NAME=\"LOSSLESS SOUND BOX" $R/etc/os-release && grep -qx ID=debian $R/etc/os-release && grep -q "par Orefie" $R/etc/motd'
# perso.txt : ce qui ne doit jamais sortir (adresses, noms), une expression par ligne ; hors de git
grep -v '^$' "$ICI/perso.txt" > motifs.txt
grep -rIiE -l -f motifs.txt $R/etc $R/boot $R/usr/local $R/root $R/var/lib/squeezeboxserver/prefs $R/var/lib/NetworkManager $R/usr/lib/systemd/system 2>/dev/null | grep -v authorized_keys > suspects.txt || true
# la signature de nos fichiers est voulue ; le même nom ailleurs est refusé
while read -r f; do sed -E 's/(Copyright \(C\) [0-9]{4}(-[0-9]{4})?|par) Orefie//' "$f" | grep -qiE -f motifs.txt && echo "$f"; done < suspects.txt > traces.txt || true
verif "aucune trace personnelle" '[ -s motifs.txt ] && [ ! -s traces.txt ]'; cat traces.txt
df -h $R $R/boot | tail -2
[ $faux = 0 ] || { echo "ARRÊT : image non livrée" >&2; exit 1; }
fstrim $R; sync; umount $R/boot $R; losetup -d "$BOUCLE"; BOUCLE=

dit "5. Contrôle du disque et compression"
BOUCLE=$(losetup -rfP --show lsb.img)
e2fsck -fn "${BOUCLE}p2" > ext4.txt 2>&1 & P1=$!
fsck.fat -n "${BOUCLE}p1" > fat.txt 2>&1 & P2=$!
sha256sum < lsb.img > avant.sha & P3=$!
xz -T0 -2 -c lsb.img > lsb.img.xz
wait $P1; wait $P2; wait $P3; tail -qn1 ext4.txt fat.txt
losetup -d "$BOUCLE"; BOUCLE=
mkdir -p "$(dirname "$SORTIE")"; cp lsb.img.xz "$SORTIE.neuf"
# relue depuis le dossier du projet : elle doit redonner exactement l'image
xz -T0 -dc "$SORTIE.neuf" | sha256sum | cmp - avant.sha && echo "image relue : identique"
mv "$SORTIE.neuf" "$SORTIE"
(cd "$(dirname "$SORTIE")" && sha256sum "$(basename "$SORTIE")"); ls -la "$SORTIE"
dit "Fini"
