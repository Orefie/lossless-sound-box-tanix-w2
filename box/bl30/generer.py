#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# generer.py [--verif] : écrit dans lsb-bl30 le code produit par ecoute_cable.py et touches.py ; --verif : compare seulement.
# Aucun programme d'Amlogic ici : notre code, et les trois instructions de 4 octets qu'il remplace en mémoire
import pathlib, re, runpy, sys
ici = pathlib.Path(__file__).resolve().parent
cible = ici.parent / "rootfs/usr/local/sbin/lsb-bl30"
P = [p for f in ("ecoute_cable.py", "touches.py") for p in runpy.run_path(str(ici / f))["P"]]
bloc = "P = [\n" + "".join('    (0x%x, "%s",\n     "%s"),\n' % (a, o.hex(), n.hex()) for a, o, n in P) + "]"
t = cible.read_text(encoding="utf-8")
neuf, n = re.subn(r"^P = \[\n.*?^\]", lambda m: bloc, t, flags=re.S | re.M)
if n != 1:
    sys.exit("lsb-bl30 : bloc P introuvable")
if "--verif" in sys.argv:
    sys.exit(None if neuf == t else "lsb-bl30 ne correspond pas à ecoute_cable.py et touches.py")
cible.write_text(neuf, encoding="utf-8", newline="\n")
