// SPDX-License-Identifier: GPL-2.0
// Copyright (C) 2026 Orefie
/* LSB : PLL du PHY Ethernet sur le quartz 24 MHz, seule horloge encore presente en veille profonde
 * (BL30 : "sysclk pll switch to 24M!"). Doc S905Y4 v0.7 : table 13-37 ETH_PLL_CTL0 (N 14:10, M 8:0,
 * sel_ref 23) et table 7-39 (porte xtal -> ETH_PLL, bit 10). 24 / 6 * 125 = 500 MHz, comme l'origine.
 * Charge par lsb-veille le temps de la veille seulement : inutile box eveillee, et soupconne de faire tomber la liaison. */
#include <linux/module.h>
#include <linux/of.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/delay.h>
#define CTL0	0x44
#define LOCK	(BIT(31) | BIT(30))
#define DIG	BIT(30)
#define RST	BIT(29)
#define EN	BIT(28)
#define ORIGINE	0x09c0040a	/* mpll_50m x 10, pose par mdio-mux-meson-g12a */
#define QUARTZ	0x0940187d	/* sel_ref 0 = clkin0 = xtal, N 6, M 125 */
static bool pose;
module_param(pose, bool, 0444);
static void __iomem *phy;
static int pll(u32 v)
{
	u32 s;

	writel(v | RST | EN, phy + CTL0);
	udelay(20);
	writel(v | EN, phy + CTL0);
	return readl_poll_timeout(phy + CTL0, s, s & DIG, 10, 100000);
}
static int __init deb(void)
{
	u32 v;

	if (!of_machine_is_compatible("amlogic,s4") && !of_machine_is_compatible("amlogic,s905w2"))
		return -ENODEV;
	phy = ioremap(0xfe028000, 0xa4);
	if (!phy)
		return -ENOMEM;
	v = readl(phy + CTL0) & ~(LOCK | RST | EN);
	if (v != ORIGINE && v != QUARTZ) {
		pr_err("lsb_ethclk: reglage inattendu %08x, rien fait\n", v);
		iounmap(phy);
		return -ENODEV;
	}
	if (pll(QUARTZ)) {
		pr_err("lsb_ethclk: PLL non verrouillee sur le quartz, retour a l'origine (%d)\n", pll(ORIGINE));
		iounmap(phy);
		return -EIO;
	}
	pose = true;
	pr_info("lsb_ethclk: PLL Ethernet sur le quartz, ctl0 %08x\n", readl(phy + CTL0));
	return 0;
}
static void __exit fin(void)
{
	pll(ORIGINE);
	iounmap(phy);
}
module_init(deb); module_exit(fin);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("LSB: horloge du PHY Ethernet sur quartz");
