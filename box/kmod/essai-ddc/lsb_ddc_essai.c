// SPDX-License-Identifier: GPL-2.0
// Copyright (C) 2026 Orefie
/* Essai unique : lit l'EDID comme hdmitx_read_edid() d'Android (sans interruption). */
#include <linux/module.h>
#include <linux/io.h>
#include <linux/delay.h>

#define BASE	0xfe300000
#define STAT	0x0105		/* bit 1 = fini, bit 0 = erreur */

static bool vitesse;
module_param(vitesse, bool, 0444);
MODULE_PARM_DESC(vitesse, "reprendre aussi les vitesses de bus d'Android");

static int __init essai_init(void)
{
	static const u8 reg[] = { 0x0c, 0x0d, 0x0e, 0x0f, 0x10, 0x11, 0x12, 0x13, 0x14 };
	static const u8 val[] = { 0x67, 0x00, 0x78, 0x00, 0x0f, 0x00, 0x20, 0x08, 0x00 };
	void __iomem *r = ioremap(BASE, 0x8000);
	u8 edid[256], st = 0;
	int i, k, n = 0;

	if (!r)
		return -ENOMEM;
	st = readb(r);
	pr_info("lsb-ddc: identifiant du bloc %#x (attendu 0x20)\n", st);
	if (st != 0x20)
		goto fin;
	if (vitesse)
		for (i = 0; i < ARRAY_SIZE(reg); i++)
			writeb(val[i], r + 0x7e00 + reg[i]);
	writeb(0x50, r + 0x7e00);
	for (n = 0; n < 256; n += 8) {
		writeb(3, r + STAT);
		writeb(n, r + 0x7e01);
		writeb(4, r + 0x7e04);
		for (i = 0; i < 10; i++) {
			usleep_range(2000, 2500);
			st = readb(r + STAT);
			if (st & 3)
				break;
		}
		if ((st & 3) != 2) {
			pr_info("lsb-ddc: octet %d : echec, etat %#x apres %d essais\n", n, st, i);
			break;
		}
		for (k = 0; k < 8; k++)
			edid[n + k] = readb(r + 0x7e20 + k);
	}
	writeb(3, r + STAT);
	if (n)
		print_hex_dump(KERN_INFO, "lsb-ddc: ", DUMP_PREFIX_OFFSET, 16, 1, edid, n, false);
fin:
	iounmap(r);
	pr_info("lsb-ddc: fin, %d octets lus\n", n);
	return 0;
}
static void __exit essai_exit(void) { }
module_init(essai_init);
module_exit(essai_exit);
MODULE_LICENSE("GPL");
