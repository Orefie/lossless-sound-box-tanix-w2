#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# paquet.sh (WSL lsb-image, root), après compiler.sh : initramfs fait dans un Debian 13 à part, puis archive et sommes dans box/veille
set -e -o pipefail
[ "${A_PART:-}" ] || exec env A_PART=1 unshare --mount --pid --fork --kill-child --propagation private bash "$0" "$@"
D=$(cd "$(dirname "$0")" && pwd); P=$(cd "$D/.." && pwd); B=/root/lsb-officiel; V=LSB-1.4; K=6.18.71-$V; R=$B/racine; N=$B/paquet
rm -rf $R $N; mkdir -p $R $N/boot $N/lib/modules $N/lib/firmware/aml
tar -xpf "$(ls -t /root/image/debian-*.tar | head -1)" --numeric-owner -C $R
mkdir -p $R/lib/modules; cp -r $B/out/lib/modules/$K $R/lib/modules/; cp -r $B/out/lib/modules/$K $N/lib/modules/
# Même contenu que sur la box : l'EDID et son crochet
install -D -m 755 $P/box/rootfs/etc/initramfs-tools/hooks/edid $R/etc/initramfs-tools/hooks/edid; mkdir -p $R/lib/firmware/edid
for c in 2 8; do python3 $P/box/tools/make_edid.py $R/lib/firmware/edid/lsb-${c}ch.bin --channels $c > /dev/null; done
cp $B/linux-LSB-1.4/.config $R/boot/config-$K
mount -t proc proc $R/proc; mount -t tmpfs tmpfs $R/tmp; mount --bind /dev $R/dev
chroot $R /usr/sbin/mkinitramfs -c xz -o /boot/initrd.img-$K $K; chroot $R lsinitramfs /boot/initrd.img-$K > $B/initramfs.txt
umount $R/dev $R/tmp $R/proc
grep -q edid/lsb-2ch.bin $B/initramfs.txt; n=$(grep -c '\.ko' $B/initramfs.txt || true); echo "initramfs : $n modules"
[ "$n" -ge 300 ] || { echo "ARRET : initramfs presque vide de pilotes (413 dans LSB-1.3)"; exit 1; }
cp $R/boot/initrd.img-$K $R/boot/config-$K $N/boot/; cp $B/linux-LSB-1.4/arch/arm64/boot/Image $N/boot/zImage-$V
mkimage -A arm64 -O linux -T ramdisk -C gzip -n uInitrd -d $N/boot/initrd.img-$K $N/boot/uInitrd-$V > /dev/null
# Micrologiciels d'Amlogic corrigés : hors de git, refaits et contrôlés par fabriquer.sh
bash $P/micrologiciels/fabriquer.sh; python3 -I $P/box/bl30/generer.py --verif
(cd $P/micrologiciels; sha256sum -c --quiet SOMMES.sha256; cp w1_wifi_fw.bin w1_bt_fw_uart.bin $N/lib/firmware/aml/)
rm -rf $R; cd $N; A=noyau-$K.tar.xz; S=$P/box/veille
tar --owner=0 --group=0 --sort=name -cf - boot lib | xz -T0 -6 > $B/$A; xz -dc $B/$A | tar -tf - > $B/liste.txt
cp $B/$A $S/; (cd $S; sha256sum $A > archive.sha256; sha256sum -c archive.sha256)
W=lib/modules/$K/kernel/drivers/net/wireless/aml_w1
sha256sum boot/zImage-$V lib/firmware/aml/*.bin lib/modules/$K/extra/*.ko lib/modules/$K/updates/*.ko $W/bt/*.ko $W/vmac/*.ko $W/mac80211/*.ko lib/modules/$K/kernel/net/{mac80211/mac80211,bluetooth/bluetooth}.ko > $S/noyau.sha256
cat $S/noyau.sha256; ls -la $S; echo TERMINE
