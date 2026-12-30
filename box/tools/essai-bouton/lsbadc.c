// SPDX-License-Identifier: GPL-2.0-or-later
// Copyright (C) 2026 Orefie
// Essai : active l'entrée ADC à chaud (surcouche DT), la rend au déchargement.
#include <linux/module.h>
#include <linux/of.h>
#include "dtbo.h"
static int id;
static int __init a(void) { return of_overlay_fdt_apply(dtbo, sizeof(dtbo), &id, NULL); }
static void __exit z(void) { of_overlay_remove(&id); }
module_init(a); module_exit(z);
MODULE_LICENSE("GPL");
