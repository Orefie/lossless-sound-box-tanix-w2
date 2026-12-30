#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — témoin Wi-Fi : routeur muet depuis 25 s environ -> relevé du pilote
# sur l'eMMC, un second 60 s plus tard. Ne redémarre rien, ne lit rien dans la puce.
export LC_ALL=C.UTF-8
D=/var/log/lsb-wifi; mkdir -p "$D"
vu() { ping -I wlan0 -c1 -W2 "$1" >/dev/null 2>&1; }
irq() { grep -E "WIFI_INT|fe088000.mmc" /proc/interrupts; }
releve() {
  { date; uname -r; cat /proc/loadavg; ip -br addr; ip route; grep -E "MemFree|MemAvail|Dirty" /proc/meminfo; cat /proc/buddyinfo
    grep wlan0 /proc/net/dev; irq; sleep 2; echo "-- 2 s après"; irq
    echo "== compteurs LSB"; grep -H . /sys/module/{vlsicomm,aml_w1_mac80211,aml_sdio}/parameters/lsb_* /sys/kernel/debug/mmc2/err_stats 2>/dev/null
    echo "== iw"; timeout 5 iw dev wlan0 link
    echo "== tâches"; ps -eLo pid,tid,stat,cls,rtprio,pcpu,wchan:32,comm --sort=-pcpu | head -40
    echo "== piles"; for t in /proc/[0-9]*/task/[0-9]*; do
      s=$(awk '/^State/ {print $2}' "$t/status" 2>/dev/null); c=$(cat "$t/comm" 2>/dev/null)
      case "$s $c" in D*|*hi_irq*|*rx_proc*|*txok*|*amlwifi*|*sdio*|*mmc*) echo "--- $c ($t) $s"; timeout 2 cat "$t/stack" 2>/dev/null;; esac; done
  } > "$1.etat" 2>&1
  dmesg > "$1.dmesg"
  sync -f "$D"
}
n=0
while sleep 5; do
  # Seulement si le réseau passe par le Wi-Fi (ni câble, ni LSB-Setup, ni Wi-Fi coupé)
  G=$(ip route show default dev wlan0 2>/dev/null | awk '{print $3; exit}')
  [ -n "$G" ] || { n=0; continue; }
  if vu "$G"; then n=0; continue; fi
  n=$((n+1)); [ $n -ge 4 ] || continue
  F=$D/$(date +%Y%m%d-%H%M%S); echo "routeur $G muet, relevé $F"; releve "$F"
  t=0; while ! vu "$G" && [ $t -lt 20 ]; do t=$((t+1)); sleep 1; done
  if [ $t -ge 20 ]; then echo "toujours muet"; releve "$F-60s"; until vu "$G"; do sleep 10; done; fi
  echo "routeur revenu"; date +"revenu à %T" >> "$F.etat"; n=0
  ls -1t "$D"/*.etat | tail -n +21 | while read -r f; do rm -f "$f" "${f%.etat}.dmesg"; done
done
