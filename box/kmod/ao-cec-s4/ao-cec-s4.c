// SPDX-License-Identifier: GPL-2.0+
/*
 * Amlogic S4 (S905W2/S905Y4/S805X2) AO CEC-B controller — LOSSLESS SOUND BOX
 *
 * Adapted from the mainline Meson G12A AO CEC driver
 * (drivers/media/cec/platform/meson/ao-cec-g12a.c, Linux 6.18):
 *   Copyright (C) 2017 Amlogic, Inc. All rights reserved
 *   Copyright (C) 2019 BayLibre, SAS — Author: Neil Armstrong
 * Modifications for the S4: Copyright (C) 2026 Orefie
 *
 * The CEC-B core is the same as on G12A/SM1 (same indirect core registers
 * through RW_REG, same interrupt bits). Differences on S4, taken from the
 * Amlogic vendor driver (hdmi_aocec_api.c, register table column "A1 and
 * later", chip data cec_s4_data):
 *   - the CEC-B window starts at AO + 0x40: GEN_CNTL 0x00, RW_REG 0x04,
 *     INTR_MASKN 0x08, INTR_CLR 0x0c, INTR_STAT 0x10 (relative to 0xfe044040);
 *   - there is no CLK_CNTL dual divider in the CEC block: the 32.768 kHz
 *     core clock comes from the peripherals clock controller
 *     (CLKID_CECB_32K_CLKOUT, its own dual divider 733/732, 8/11);
 *   - CTRL2 is set to the vendor arbitration time (8).
 *
 * Physical address: the connector uses a forced EDID (needed for audio), so
 * it cannot supply the real one; lsb-cec reads it from the amplifier over DDC.
 * Without an "hdmi-phandle" in the DT, the adapter advertises
 * CEC_CAP_PHYS_ADDR and user space sets it (cec-ctl --phys-addr).
 */

#include <linux/bitfield.h>
#include <linux/clk.h>
#include <linux/device.h>
#include <linux/io.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm.h>
#include <linux/interrupt.h>
#include <linux/regmap.h>
#include <media/cec.h>
#include <media/cec-notifier.h>

/* CEC-B window registers (base = AO + 0x40) */
#define CECB_GEN_CNTL_REG		0x00
#define CECB_GEN_CNTL_RESET		BIT(0)
#define CECB_GEN_CNTL_CLK_ENABLE	1
#define CECB_GEN_CNTL_CLK_CTRL_MASK	GENMASK(2, 1)
#define CECB_GEN_CNTL_SYS_CLK_EN	BIT(3)
#define CECB_GEN_CNTL_FILTER_TICK_1US	1
#define CECB_GEN_CNTL_FILTER_TICK_SEL	GENMASK(9, 8)
#define CECB_GEN_CNTL_FILTER_DEL	GENMASK(14, 12)

#define CECB_RW_REG			0x04
#define CECB_RW_ADDR			GENMASK(7, 0)
#define CECB_RW_WR_DATA			GENMASK(15, 8)
#define CECB_RW_WRITE_EN		BIT(16)
#define CECB_RW_BUS_BUSY		BIT(23)
#define CECB_RW_RD_DATA			GENMASK(31, 24)

#define CECB_INTR_MASKN_REG		0x08
#define CECB_INTR_CLR_REG		0x0c
#define CECB_INTR_STAT_REG		0x10

#define CECB_INTR_DONE			BIT(0)
#define CECB_INTR_EOM			BIT(1)
#define CECB_INTR_NACK			BIT(2)
#define CECB_INTR_ARB_LOSS		BIT(3)
#define CECB_INTR_INITIATOR_ERR		BIT(4)
#define CECB_INTR_FOLLOWER_ERR		BIT(5)

/* CEC-B core registers (indirect, through CECB_RW_REG) */
#define CECB_CTRL		0x00
#define CECB_CTRL_SEND		BIT(0)
#define CECB_CTRL_TYPE		GENMASK(2, 1)
#define CECB_CTRL_TYPE_RETRY	0
#define CECB_CTRL_TYPE_NEW	1
#define CECB_CTRL_TYPE_NEXT	2
#define CECB_CTRL2		0x01
#define CECB_CTRL2_S4		0x08	/* vendor: CEC_B_ARB_TIME */
#define CECB_LADD_LOW		0x05
#define CECB_LADD_HIGH		0x06
#define CECB_TX_CNT		0x07
#define CECB_RX_CNT		0x08
#define CECB_TX_DATA00		0x10
#define CECB_RX_DATA00		0x20
#define CECB_LOCK_BUF		0x30
#define CECB_LOCK_BUF_EN	BIT(0)

struct meson_ao_cec_s4_device {
	struct platform_device		*pdev;
	struct regmap			*regmap;
	struct regmap			*regmap_cec;
	struct cec_notifier		*notify;
	struct cec_adapter		*adap;
	struct cec_msg			rx_msg;
	struct clk			*core;
	struct clk			*pclk;
};

static const struct regmap_config meson_ao_cec_s4_regmap_conf = {
	.reg_bits = 8,
	.val_bits = 32,
	.reg_stride = 4,
	.max_register = CECB_INTR_STAT_REG,
};

static int meson_ao_cec_s4_read(void *context, unsigned int addr,
				unsigned int *data)
{
	struct meson_ao_cec_s4_device *ao_cec = context;
	u32 reg = FIELD_PREP(CECB_RW_ADDR, addr);
	int ret;

	ret = regmap_write(ao_cec->regmap, CECB_RW_REG, reg);
	if (ret)
		return ret;

	ret = regmap_read_poll_timeout(ao_cec->regmap, CECB_RW_REG, reg,
				       !(reg & CECB_RW_BUS_BUSY), 5, 1000);
	if (ret)
		return ret;

	ret = regmap_read(ao_cec->regmap, CECB_RW_REG, &reg);
	*data = FIELD_GET(CECB_RW_RD_DATA, reg);

	return ret;
}

static int meson_ao_cec_s4_write(void *context, unsigned int addr,
				 unsigned int data)
{
	struct meson_ao_cec_s4_device *ao_cec = context;
	u32 reg = FIELD_PREP(CECB_RW_ADDR, addr) |
		  FIELD_PREP(CECB_RW_WR_DATA, data) |
		  CECB_RW_WRITE_EN;

	return regmap_write(ao_cec->regmap, CECB_RW_REG, reg);
}

static const struct regmap_config meson_ao_cec_s4_cec_regmap_conf = {
	.name = "core",
	.reg_bits = 8,
	.val_bits = 8,
	.reg_read = meson_ao_cec_s4_read,
	.reg_write = meson_ao_cec_s4_write,
	.max_register = 0xffff,
};

static void meson_ao_cec_s4_irq_setup(struct meson_ao_cec_s4_device *ao_cec,
				      bool enable)
{
	u32 cfg = CECB_INTR_DONE | CECB_INTR_EOM | CECB_INTR_NACK |
		  CECB_INTR_ARB_LOSS | CECB_INTR_INITIATOR_ERR |
		  CECB_INTR_FOLLOWER_ERR;

	regmap_write(ao_cec->regmap, CECB_INTR_MASKN_REG, enable ? cfg : 0);
}

static void meson_ao_cec_s4_irq_rx(struct meson_ao_cec_s4_device *ao_cec)
{
	int i, ret;
	u32 val;

	ret = regmap_read(ao_cec->regmap_cec, CECB_RX_CNT, &val);

	ao_cec->rx_msg.len = val;
	if (ao_cec->rx_msg.len > CEC_MAX_MSG_SIZE)
		ao_cec->rx_msg.len = CEC_MAX_MSG_SIZE;

	for (i = 0; i < ao_cec->rx_msg.len; i++) {
		ret |= regmap_read(ao_cec->regmap_cec, CECB_RX_DATA00 + i, &val);
		ao_cec->rx_msg.msg[i] = val & 0xff;
	}

	ret |= regmap_write(ao_cec->regmap_cec, CECB_LOCK_BUF, 0);
	if (ret)
		return;

	cec_received_msg(ao_cec->adap, &ao_cec->rx_msg);
}

static irqreturn_t meson_ao_cec_s4_irq(int irq, void *data)
{
	struct meson_ao_cec_s4_device *ao_cec = data;
	u32 stat;

	regmap_read(ao_cec->regmap, CECB_INTR_STAT_REG, &stat);

	return stat ? IRQ_WAKE_THREAD : IRQ_NONE;
}

static irqreturn_t meson_ao_cec_s4_irq_thread(int irq, void *data)
{
	struct meson_ao_cec_s4_device *ao_cec = data;
	u32 stat;

	regmap_read(ao_cec->regmap, CECB_INTR_STAT_REG, &stat);
	regmap_write(ao_cec->regmap, CECB_INTR_CLR_REG, stat);

	if (stat & CECB_INTR_DONE)
		cec_transmit_attempt_done(ao_cec->adap, CEC_TX_STATUS_OK);

	if (stat & CECB_INTR_EOM)
		meson_ao_cec_s4_irq_rx(ao_cec);

	if (stat & CECB_INTR_NACK)
		cec_transmit_attempt_done(ao_cec->adap, CEC_TX_STATUS_NACK);

	if (stat & CECB_INTR_ARB_LOSS) {
		regmap_write(ao_cec->regmap_cec, CECB_TX_CNT, 0);
		regmap_update_bits(ao_cec->regmap_cec, CECB_CTRL,
				   CECB_CTRL_SEND | CECB_CTRL_TYPE, 0);
		cec_transmit_attempt_done(ao_cec->adap, CEC_TX_STATUS_ARB_LOST);
	}

	if (stat & CECB_INTR_INITIATOR_ERR)
		cec_transmit_attempt_done(ao_cec->adap, CEC_TX_STATUS_ERROR);

	if (stat & CECB_INTR_FOLLOWER_ERR)
		regmap_write(ao_cec->regmap_cec, CECB_LOCK_BUF, 0);

	return IRQ_HANDLED;
}

static int meson_ao_cec_s4_set_log_addr(struct cec_adapter *adap,
					u8 logical_addr)
{
	struct meson_ao_cec_s4_device *ao_cec = adap->priv;
	int ret;

	if (logical_addr == CEC_LOG_ADDR_INVALID) {
		regmap_write(ao_cec->regmap_cec, CECB_LADD_LOW, 0);
		regmap_write(ao_cec->regmap_cec, CECB_LADD_HIGH, 0);
		return 0;
	} else if (logical_addr < 8) {
		ret = regmap_update_bits(ao_cec->regmap_cec, CECB_LADD_LOW,
					 BIT(logical_addr), BIT(logical_addr));
	} else {
		ret = regmap_update_bits(ao_cec->regmap_cec, CECB_LADD_HIGH,
					 BIT(logical_addr - 8),
					 BIT(logical_addr - 8));
	}

	/* Always set Broadcast/Unregistered 15 address */
	ret |= regmap_update_bits(ao_cec->regmap_cec, CECB_LADD_HIGH,
				  BIT(CEC_LOG_ADDR_UNREGISTERED - 8),
				  BIT(CEC_LOG_ADDR_UNREGISTERED - 8));

	return ret ? -EIO : 0;
}

static int meson_ao_cec_s4_transmit(struct cec_adapter *adap, u8 attempts,
				    u32 signal_free_time, struct cec_msg *msg)
{
	struct meson_ao_cec_s4_device *ao_cec = adap->priv;
	unsigned int type;
	int ret, i;
	u32 val;

	/* RX in progress? */
	ret = regmap_read(ao_cec->regmap_cec, CECB_LOCK_BUF, &val);
	if (ret)
		return ret;
	if (val & CECB_LOCK_BUF_EN)
		return -EBUSY;

	/* TX busy? */
	ret = regmap_read(ao_cec->regmap_cec, CECB_CTRL, &val);
	if (ret)
		return ret;
	if (val & CECB_CTRL_SEND)
		return -EBUSY;

	switch (signal_free_time) {
	case CEC_SIGNAL_FREE_TIME_RETRY:
		type = CECB_CTRL_TYPE_RETRY;
		break;
	case CEC_SIGNAL_FREE_TIME_NEXT_XFER:
		type = CECB_CTRL_TYPE_NEXT;
		break;
	case CEC_SIGNAL_FREE_TIME_NEW_INITIATOR:
	default:
		type = CECB_CTRL_TYPE_NEW;
		break;
	}

	for (i = 0; i < msg->len; i++)
		ret |= regmap_write(ao_cec->regmap_cec, CECB_TX_DATA00 + i,
				    msg->msg[i]);

	ret |= regmap_write(ao_cec->regmap_cec, CECB_TX_CNT, msg->len);
	if (ret)
		return -EIO;

	return regmap_update_bits(ao_cec->regmap_cec, CECB_CTRL,
				  CECB_CTRL_SEND | CECB_CTRL_TYPE,
				  CECB_CTRL_SEND |
				  FIELD_PREP(CECB_CTRL_TYPE, type));
}

static int meson_ao_cec_s4_adap_enable(struct cec_adapter *adap, bool enable)
{
	struct meson_ao_cec_s4_device *ao_cec = adap->priv;

	meson_ao_cec_s4_irq_setup(ao_cec, false);

	regmap_update_bits(ao_cec->regmap, CECB_GEN_CNTL_REG,
			   CECB_GEN_CNTL_RESET, CECB_GEN_CNTL_RESET);

	if (!enable)
		return 0;

	/* Glitch filter: 7 x 1 us */
	regmap_update_bits(ao_cec->regmap, CECB_GEN_CNTL_REG,
			   CECB_GEN_CNTL_FILTER_TICK_SEL |
			   CECB_GEN_CNTL_FILTER_DEL,
			   FIELD_PREP(CECB_GEN_CNTL_FILTER_TICK_SEL,
				      CECB_GEN_CNTL_FILTER_TICK_1US) |
			   FIELD_PREP(CECB_GEN_CNTL_FILTER_DEL, 7));

	regmap_update_bits(ao_cec->regmap, CECB_GEN_CNTL_REG,
			   CECB_GEN_CNTL_SYS_CLK_EN, CECB_GEN_CNTL_SYS_CLK_EN);

	/* Gated clock (normal mode) */
	regmap_update_bits(ao_cec->regmap, CECB_GEN_CNTL_REG,
			   CECB_GEN_CNTL_CLK_CTRL_MASK,
			   FIELD_PREP(CECB_GEN_CNTL_CLK_CTRL_MASK,
				      CECB_GEN_CNTL_CLK_ENABLE));

	regmap_update_bits(ao_cec->regmap, CECB_GEN_CNTL_REG,
			   CECB_GEN_CNTL_RESET, 0);

	regmap_write(ao_cec->regmap_cec, CECB_CTRL2, CECB_CTRL2_S4);

	meson_ao_cec_s4_irq_setup(ao_cec, true);

	return 0;
}

static const struct cec_adap_ops meson_ao_cec_s4_ops = {
	.adap_enable = meson_ao_cec_s4_adap_enable,
	.adap_log_addr = meson_ao_cec_s4_set_log_addr,
	.adap_transmit = meson_ao_cec_s4_transmit,
};

static int meson_ao_cec_s4_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct meson_ao_cec_s4_device *ao_cec;
	struct device *hdmi_dev = NULL;
	u32 caps = CEC_CAP_DEFAULTS;
	void __iomem *base;
	unsigned long rate;
	int ret, irq;

	if (of_property_present(dev->of_node, "hdmi-phandle")) {
		hdmi_dev = cec_notifier_parse_hdmi_phandle(dev);
		if (IS_ERR(hdmi_dev))
			return PTR_ERR(hdmi_dev);
		caps |= CEC_CAP_CONNECTOR_INFO;
	} else {
		caps |= CEC_CAP_PHYS_ADDR;
	}

	ao_cec = devm_kzalloc(dev, sizeof(*ao_cec), GFP_KERNEL);
	if (!ao_cec)
		return -ENOMEM;
	ao_cec->pdev = pdev;

	ao_cec->adap = cec_allocate_adapter(&meson_ao_cec_s4_ops, ao_cec,
					    "meson_s4_ao_cec", caps,
					    CEC_MAX_LOG_ADDRS);
	if (IS_ERR(ao_cec->adap))
		return PTR_ERR(ao_cec->adap);
	ao_cec->adap->owner = THIS_MODULE;

	base = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(base)) {
		ret = PTR_ERR(base);
		goto out_adapter;
	}

	ao_cec->regmap = devm_regmap_init_mmio(dev, base,
					       &meson_ao_cec_s4_regmap_conf);
	if (IS_ERR(ao_cec->regmap)) {
		ret = PTR_ERR(ao_cec->regmap);
		goto out_adapter;
	}

	ao_cec->regmap_cec = devm_regmap_init(dev, NULL, ao_cec,
					      &meson_ao_cec_s4_cec_regmap_conf);
	if (IS_ERR(ao_cec->regmap_cec)) {
		ret = PTR_ERR(ao_cec->regmap_cec);
		goto out_adapter;
	}

	/* System gate of the CEC block (optional) */
	ao_cec->pclk = devm_clk_get_optional_enabled(dev, "pclk");
	if (IS_ERR(ao_cec->pclk)) {
		ret = dev_err_probe(dev, PTR_ERR(ao_cec->pclk), "pclk\n");
		goto out_adapter;
	}

	/* 32.768 kHz core clock from the clock controller */
	ao_cec->core = devm_clk_get(dev, "core");
	if (IS_ERR(ao_cec->core)) {
		ret = dev_err_probe(dev, PTR_ERR(ao_cec->core), "core clock\n");
		goto out_adapter;
	}
	ret = clk_set_rate(ao_cec->core, 32768);
	if (ret)
		dev_warn(dev, "clk_set_rate(32768) failed: %d\n", ret);
	ret = clk_prepare_enable(ao_cec->core);
	if (ret) {
		dev_err(dev, "core clock enable failed\n");
		goto out_adapter;
	}
	rate = clk_get_rate(ao_cec->core);
	if (rate < 32000 || rate > 33500)
		dev_warn(dev, "core clock is %lu Hz, expected 32768\n", rate);

	irq = platform_get_irq(pdev, 0);
	if (irq < 0) {
		ret = irq;
		goto out_core_clk;
	}
	ret = devm_request_threaded_irq(dev, irq, meson_ao_cec_s4_irq,
					meson_ao_cec_s4_irq_thread,
					0, NULL, ao_cec);
	if (ret) {
		dev_err(dev, "irq request failed\n");
		goto out_core_clk;
	}

	platform_set_drvdata(pdev, ao_cec);

	if (hdmi_dev) {
		ao_cec->notify = cec_notifier_cec_adap_register(hdmi_dev, NULL,
								ao_cec->adap);
		if (!ao_cec->notify) {
			ret = -ENOMEM;
			goto out_core_clk;
		}
	}

	ret = cec_register_adapter(ao_cec->adap, dev);
	if (ret < 0)
		goto out_notify;

	/* Keep the core in reset until the adapter is enabled */
	regmap_write(ao_cec->regmap, CECB_GEN_CNTL_REG, CECB_GEN_CNTL_RESET);

	dev_info(dev, "S4 AO CEC-B ready, core clock %lu Hz%s\n", rate,
		 hdmi_dev ? "" : ", physical address set by user space");

	return 0;

out_notify:
	if (ao_cec->notify)
		cec_notifier_cec_adap_unregister(ao_cec->notify, ao_cec->adap);
out_core_clk:
	clk_disable_unprepare(ao_cec->core);
out_adapter:
	cec_delete_adapter(ao_cec->adap);
	dev_err(dev, "CEC controller registration failed\n");
	return ret;
}

static void meson_ao_cec_s4_remove(struct platform_device *pdev)
{
	struct meson_ao_cec_s4_device *ao_cec = platform_get_drvdata(pdev);

	if (ao_cec->notify)
		cec_notifier_cec_adap_unregister(ao_cec->notify, ao_cec->adap);
	cec_unregister_adapter(ao_cec->adap);
	clk_disable_unprepare(ao_cec->core);
}

/*
 * The BL30 firmware uses the CEC block while the SoC sleeps: on wake-up the
 * interrupts are masked and a received message may still lock the buffer, so
 * every transmit would return -EBUSY. Set the core up again, with the logical
 * addresses the CEC framework still believes are claimed.
 */
static int meson_ao_cec_s4_resume(struct device *dev)
{
	struct meson_ao_cec_s4_device *ao_cec = dev_get_drvdata(dev);
	struct cec_adapter *adap = ao_cec->adap;
	int i, ret = 0;

	mutex_lock(&adap->lock);
	if (adap->is_enabled) {
		ret = meson_ao_cec_s4_adap_enable(adap, true);
		for (i = 0; !ret && i < adap->log_addrs.num_log_addrs; i++)
			if (adap->log_addrs.log_addr[i] != CEC_LOG_ADDR_INVALID)
				ret = meson_ao_cec_s4_set_log_addr(adap,
						adap->log_addrs.log_addr[i]);
	} else {
		regmap_write(ao_cec->regmap, CECB_GEN_CNTL_REG,
			     CECB_GEN_CNTL_RESET);
	}
	mutex_unlock(&adap->lock);

	if (ret)
		dev_err(dev, "CEC setup after resume failed: %d\n", ret);
	return 0;
}

static DEFINE_SIMPLE_DEV_PM_OPS(meson_ao_cec_s4_pm_ops, NULL,
				meson_ao_cec_s4_resume);

static const struct of_device_id meson_ao_cec_s4_of_match[] = {
	{ .compatible = "amlogic,meson-s4-ao-cec" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, meson_ao_cec_s4_of_match);

static struct platform_driver meson_ao_cec_s4_driver = {
	.probe	= meson_ao_cec_s4_probe,
	.remove	= meson_ao_cec_s4_remove,
	.driver	= {
		.name = "meson-ao-cec-s4",
		.of_match_table = meson_ao_cec_s4_of_match,
		.pm = pm_sleep_ptr(&meson_ao_cec_s4_pm_ops),
	},
};
module_platform_driver(meson_ao_cec_s4_driver);

MODULE_DESCRIPTION("Amlogic S4 AO CEC-B controller (LOSSLESS SOUND BOX)");
MODULE_AUTHOR("Neil Armstrong <narmstrong@baylibre.com>");
MODULE_LICENSE("GPL");
