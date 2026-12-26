/* SPDX-License-Identifier: GPL-2.0-only OR GPL-3.0-only */
/* c6_sdr_link.h: the conversation with the chip: resync, fetch one frame, account for it. Kept apart from the module so that tests/link_test.c can run
 * it, unchanged, against the firmware's own transmit queue. The caller holds the SDIO host.
 * Copyright (C) 2026 Keven Crick */
#ifndef C6_SDR_LINK_H
#define C6_SDR_LINK_H

#include "c6sdr_proto.h"

struct c6_link {
	struct sdio_func *func;
	u8 *buf;		/* one frame, DMA-capable */
	u32 rd;			/* bytes taken so far, modulo 2^20 */
	u32 token;
	/* what the last good frame said */
	bool have_last;
	u32 last_seq, last_run;
	/* counters, shown in sysfs */
	u64 frames, bytes, crc_errors, bad_frames, seq_gaps, frames_missing, io_errors, resyncs, runs;
};

/* After this the next byte of the FIFO is the first byte of a frame. Costs at most the one frame that was on offer; its number is then missing in seq. */
static int c6_link_resync(struct c6_link *l)
{
	int err = 0, i;
	u32 ack;

	l->resyncs++;
	ack = sdio_readl(l->func, C6SDR_REG_ACK, &err);
	if (err)
		return err;
	l->token++;
	if (l->token == ack)
		l->token++;
	sdio_writel(l->func, l->token, C6SDR_REG_TOKEN, &err);
	for (i = 0; !err && i < 200; i++) {
		if (sdio_readl(l->func, C6SDR_REG_ACK, &err) == l->token && !err) {
			l->rd = sdio_readl(l->func, C6SDR_REG_BASE, &err) & C6SDR_LEN_MASK;
			return err;
		}
		usleep_range(500, 1000);
	}
	return err ? err : -ETIMEDOUT;
}

/* 1: a frame is in l->buf, 0: nothing on offer, negative: the caller must resync */
static int c6_link_fetch(struct c6_link *l)
{
	int err = 0;
	u32 avail = (sdio_readl(l->func, C6SDR_REG_PKT_LEN, &err) - l->rd) & C6SDR_LEN_MASK;

	if (err)
		return err;
	if (!avail)
		return 0;
	if (avail != C6SDR_FRAME_BYTES)	/* the chip offers exactly one frame at a time */
		return -EPROTO;
	/* Incrementing address (OP code 1), as the chip's protocol demands. sdio_readsb() would send a fixed address. */
	err = sdio_memcpy_fromio(l->func, l->buf, C6SDR_FIFO_END - C6SDR_FRAME_BYTES, C6SDR_FRAME_BYTES);
	if (err)
		return err;
	l->rd = (l->rd + C6SDR_FRAME_BYTES) & C6SDR_LEN_MASK;
	return 1;
}

/* Counts, never filters: the reader gets damaged frames too and judges for itself. */
static void c6_link_account(struct c6_link *l)
{
	const struct c6sdr_head *h = (const void *)l->buf;
	const struct c6sdr_tail *t = (const void *)(l->buf + C6SDR_FRAME_BYTES - C6SDR_TAIL_BYTES);
	u32 seq = le32_to_cpu(h->seq), run = le32_to_cpu(h->run);

	l->frames++;
	l->bytes += C6SDR_FRAME_BYTES;
	if (le32_to_cpu(h->magic) != C6SDR_MAGIC || h->version != C6SDR_VERSION) {
		l->bad_frames++;
		return;
	}
	if ((crc32_le(~0U, l->buf, C6SDR_FRAME_BYTES - 4) ^ ~0U) != le32_to_cpu(t->crc)) {
		l->crc_errors++;
		return;
	}
	if (!l->have_last || run != l->last_run) {
		l->runs++;
	} else if (seq != l->last_seq + 1) {
		l->seq_gaps++;
		l->frames_missing += (u32)(seq - l->last_seq - 1);
	}
	l->have_last = true;
	l->last_run = run;
	l->last_seq = seq;
}

#endif
