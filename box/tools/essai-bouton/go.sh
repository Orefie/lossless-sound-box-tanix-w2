# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
set -e
D=$HOME/lsb-suspend/essai-bouton; rm -rf $D; mkdir -p $D; cp "$(dirname "$0")"/{lsbadc.c,o.dts,Makefile} $D; cd $D
for c in SAR_ADC SARADC_SEL SARADC; do n=$(awk -v k=CLKID_$c '$2==k{print $3}' $HOME/lsb-suspend/linux-LSB-1.2/include/dt-bindings/clock/amlogic,s4-peripherals-clkc.h); echo "CLK_$c = $n"; sed -i "s/CLK_$c\b/$n/g" o.dts; done
$HOME/lsb-suspend/linux-LSB-1.2/scripts/dtc/dtc -@ -I dts -O dtb -o o.dtbo o.dts
{ echo "#include <linux/types.h>"; echo "static const u8 dtbo[] __aligned(8) = {"; od -An -v -tx1 o.dtbo | sed "s/ \([0-9a-f][0-9a-f]\)/0x\1,/g"; echo "};"; } > dtbo.h
T=$HOME/lsb-suspend/linux-LSB-1.2; cat $T/include/config/kernel.release; ls $T/Module.symvers
make -C $T M=$D ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC=/usr/bin/aarch64-linux-gnu-gcc-14 modules 2>&1 | tail -8
modinfo lsbadc.ko | grep -E "vermagic|depends"; cp lsbadc.ko "$(dirname "$0")"/
sed -n '/meson_sar_adc_s4_param = {/,/^};/p' $T/drivers/iio/adc/meson_saradc.c
