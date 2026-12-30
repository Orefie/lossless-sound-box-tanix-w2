# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — démarrage eMMC avec le U-Boot Amlogic d'origine.
# Ce U-Boot ignore le MBR Linux et ne lit que la table Amlogic (ept) :
# BOOT_EMMC commence exactement au début d'une partition Amlogic (data après
# ampart), dont le numéro (hexadécimal pour U-Boot) remplace @PART@ (généré par box/tools/clone-to-emmc.sh).
echo "LSB: boot eMMC (mmc 1:@PART@)"
setenv kernel_addr 0x11000000
setenv initrd_addr 0x15000000
setenv dtb_addr 0x1000000
setenv env_addr 0x1040000
# LSB_VOUT (optionnel, dans uEnv.txt) : mode vidéo HDMI d'U-Boot, ex. 1024x600p60hz.
# Le pilote HDMI S4 de Linux ne reprogramme jamais l'horloge pixel : elle reste
# celle d'U-Boot (outputmode=1080p60hz par défaut), quel que soit le mode Linux.
# LSB_COLOR (optionnel) : format couleur d'U-Boot avant vout, ex. rgb,8bit (défaut de l'env : 444,10bit).
# LSB_VOUT_WAIT=N (debug) : réaffiche le logo et attend N s avant de lancer Linux.
if fatload mmc 1:@PART@ ${env_addr} uEnv.txt; then env import -t ${env_addr} ${filesize}; if printenv LSB_VOUT; then if printenv LSB_COLOR; then setenv colorattribute ${LSB_COLOR}; fi; echo "LSB: vout ${LSB_VOUT} ${colorattribute}"; vout output ${LSB_VOUT}; if printenv LSB_VOUT_WAIT; then osd open; osd clear; run load_bmp_logo; bmp scale; sleep ${LSB_VOUT_WAIT}; fi; fi; setenv bootargs ${APPEND}; if printenv mac; then setenv bootargs ${bootargs} mac=${mac}; elif printenv eth_mac; then setenv bootargs ${bootargs} mac=${eth_mac}; elif printenv ethaddr; then setenv bootargs ${bootargs} mac=${ethaddr}; fi; if fatload mmc 1:@PART@ ${kernel_addr} ${LINUX}; then if fatload mmc 1:@PART@ ${initrd_addr} ${INITRD}; then if fatload mmc 1:@PART@ ${dtb_addr} ${FDT}; then fdt addr ${dtb_addr}; booti ${kernel_addr} ${initrd_addr} ${dtb_addr}; fi; fi; fi; fi
