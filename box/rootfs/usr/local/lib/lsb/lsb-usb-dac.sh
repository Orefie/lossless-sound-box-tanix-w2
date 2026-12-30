#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — réglage propre à l'enceinte USB, avant squeezelite@usb
id=$(tr : - 2>/dev/null </proc/asound/USBDAC/usbid)
conf="/etc/squeezelite/usb.d/$id.conf"
ln -sfn "$conf" /run/lsb-usb.conf
# Volume dans l'enceinte : départ au minimum, LMS envoie ensuite le sien
if grep -qs '^EXTRA=.*-V PCM' "$conf"; then
    amixer -q -c USBDAC sset PCM 0
fi
exit 0
