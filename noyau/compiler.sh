#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# compiler.sh (WSL lsb-image, root) : noyau LSB-1.4 = Linux 6.18.71 officiel (kernel.org) + pilote W1 (w1.commit) + correctifs/ + config. N'installe rien
# Suite : paquet.sh fabrique l'initramfs et l'archive que l'image et install.sh posent
set -e -o pipefail
D=$(cd "$(dirname "$0")" && pwd); P=$(cd "$D/.." && pwd); B=/root/lsb-officiel; V=6.18.71; L=$B/linux-LSB-1.4; K=$V-LSB-1.4
M="ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=aarch64-linux-gnu-gcc-14 LOCALVERSION="
mkdir -p $B; cd $B
# Sources : archive officielle, empreinte publiée par kernel.org
U=https://cdn.kernel.org/pub/linux/kernel/v6.x
[ -s sommes.asc ] || curl -sS -f -o sommes.asc $U/sha256sums.asc
[ -s linux-$V.tar.xz ] || curl -sS -f -o linux-$V.tar.xz $U/linux-$V.tar.xz
grep " linux-$V.tar.xz\$" sommes.asc | sha256sum -c --quiet
# Pilote W1 : dépôt Orefie/aml-w1-linux-6.x-mac80211 au commit fixé dans w1.commit (git en garantit le contenu)
C=$(cat $D/w1.commit); G=$B/w1-$C
if [ ! -d $G ]; then
    rm -rf $G.neuf; git init -q $G.neuf; git -C $G.neuf config core.autocrlf false
    git -C $G.neuf fetch -q --depth 1 https://github.com/Orefie/aml-w1-linux-6.x-mac80211 $C
    git -C $G.neuf checkout -q $C -- wifi/w1; mv $G.neuf $G
fi
# Ni nom ni adresse du PC dans le noyau
export KBUILD_BUILD_USER=lsb KBUILD_BUILD_HOST=lsb
# Arbre : le pilote, puis nos correctifs un par un, sans approximation. Un arbre d'une autre recette n'est jamais réutilisé
R=$(cat $D/w1.commit $D/correctifs/*.patch | sha256sum | cut -c1-64)
if [ -d $L ] && [ "$(cat $L/.lsb-recette 2>/dev/null)" != $R ]; then echo "ARRET : $L vient d'une autre recette, le renommer"; exit 1; fi
if [ ! -d $L ]; then
    rm -rf neuf; mkdir neuf; tar -xf linux-$V.tar.xz -C neuf --strip-components=1
    W=neuf/drivers/net/wireless/aml_w1; mkdir $W; cp -r $G/wifi/w1/{bt,common,mac80211,vmac} $W/; find $W -name '*.txt' -delete -o -name '*.conf' -delete
    for p in $D/correctifs/*.patch; do echo "$(basename $p)"; patch -d neuf -p1 -s -F0 --no-backup-if-mismatch < $p; done
    echo $R > neuf/.lsb-recette; mv neuf $L
fi
cd $L; cp $D/config .config; make -s $M olddefconfig; diff $D/config .config
[ "$(make -s $M kernelrelease)" = $K ]
nice make -j14 $M Image modules > $B/LSB-1.4.log 2>&1 || { grep -E "error|\*\*\*" $B/LSB-1.4.log | head -20; exit 1; }
# Modules à part
E=$B/ext; O=$B/out; rm -rf $E $O; mkdir -p $E $O; cp -r $P/box/kmod/ao-cec-s4 $P/box/kmod/axg-spdifout $D/ethclk $E/
for n in ao-cec-s4 axg-spdifout ethclk; do make -s $M M=$E/$n modules; done
make -s -j14 $M INSTALL_MOD_PATH=$O INSTALL_MOD_STRIP=1 modules_install > $B/inst.log 2>&1
X=$O/lib/modules/$K; mkdir -p $X/updates $X/extra; cp $E/ao-cec-s4/*.ko $E/axg-spdifout/*.ko $X/updates/; cp $E/ethclk/*.ko $X/extra/
aarch64-linux-gnu-strip --strip-debug $X/updates/*.ko $X/extra/*.ko; rm -f $X/build $X/source; /sbin/depmod -b $O $K
# Contrôles
echo "modules $(find $X -name '*.ko' | wc -l), autre version : $(find $X -name '*.ko' -print0 | xargs -0 -P8 -n50 modinfo -F vermagic | grep -vc "^$K " || true), symboles inconnus : $(/sbin/depmod -n -e -F System.map -b $O $K 2>&1 >/dev/null | wc -l)"
ls -la arch/arm64/boot/Image; echo TERMINE
