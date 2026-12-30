#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — Wi-Fi + Bluetooth Amlogic W1 (W155S1). La puce est commune : le Wi-Fi l'alimente,
# le Bluetooth (hci_uart, bloqué pour udev) se charge après.
for m in rfkill cfg80211 mac80211 aml_sdio; do modprobe $m 2>/dev/null; done
sleep 2
# LSB-1.2 et suivants : aml_w1_mac80211 ; noyaux d'avant : vlsicomm
if modinfo aml_w1_mac80211 >/dev/null 2>&1; then modprobe aml_w1_mac80211; else modprobe vlsicomm; fi
modprobe sdio_bt 2>/dev/null
sleep 1
modprobe bluetooth 2>/dev/null
modprobe hci_uart 2>/dev/null
exit 0
