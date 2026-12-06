@ takeover.S - stop QNX on both Krait cores of the BlackBerry Classic and start Linux.
@
@ Position-independent ARM code, entered as two QNX interrupt handlers attached by
@ tools/loader/loader.py:
@
@   cpu0_entry  on the clock interrupt (GIC 18), which QNX delivers to core 0 only;
@   cpu1_entry  on GIC 47, an interrupt free on the Classic that cpu0_entry points at
@               core 1 and makes pending.
@
@ Both run in SVC mode with QNX's page tables (tools/phase1/isrprobe.py, cpu1isr.py).
@ Each core switches to our own first-level table (tools/loader/plan.py): all RAM mapped
@ 1:1 as Normal non-cacheable, peripherals 1:1 as Device, plus a second mapping of this
@ code at the virtual address QNX gave it. Then it continues at the code's physical
@ address. From that point no cacheable access is made, so the caches only hold what
@ QNX left there:
@
@   both cores  invalidate (no write-back) the cache lines of our own buffers, so a stale
@               dirty line from QNX can never be written over them;
@   core 1      cleans and invalidates its L1, turns its MMU off and waits in a loop for a
@               start address (P_RELEASE), in memory Linux is not given;
@   core 0      waits for core 1, completes the clock interrupt in the GIC (Linux needs
@               that interrupt for its own timer), turns the distributor off, cleans and
@               invalidates L1 and L2, turns its MMU off, does the register writes and
@               copies listed in the parameter block, checks each copy against its sum,
@               invalidates the caches again and jumps to the kernel with r0 = 0,
@               r1 = machine number, r2 = ATAGS.
@
@ Progress goes to P_PROGRESS (core 0) and P_PARKED (core 1), and P_PROGRESS also to
@ P_CRUMB_PA when set, a fixed address that can be read back from BB10 after a reset.
@ A watchdog reset turns into a hard one on the next boot (BB10's reset_cause), which
@ wipes RAM; so the run can also reset the phone on purpose when progress reaches
@ P_RESET_AT: PS_HOLD low as the kernel's msm_restart does, and in case that does not
@ reset (it did not in the second real start), the apps watchdog set to bite at once. A
@ reset right away means that step was reached.
@
@ Test picture: with P_FB set, core 0 also shows four bands (red, green, blue, white) on the
@ panel right before the jump, the way the kernel's board file will drive the display:
@ MDP and DSI clocks on, DSI PLL started if off, MDP SMMU in bypass, pipe RGB1 on P_FB,
@ overlay 0 sent (docs/hardware/display.md). The panel keeps the picture, so it stays
@ while the kernel starts. Progress 0x110-0x114, errors 0xe03-0xe05.
@
@ The set/way loop follows the cache maintenance example in the ARM Architecture
@ Reference Manual (ARMv7-A/R, "Performing cache maintenance operations").
@
@ Copyright (c) 2026, Lorenzo Giannoccaro. GPL-3.0.

	.syntax unified
	.arch armv7-a
	.arm
	.text

@ ---- parameter block, keep in sync with tools/loader/plan.py ----
	.equ P_MAGIC,      0x000
	.equ P_VERSION,    0x004
	.equ P_GO,         0x008
	.equ P_PROGRESS,   0x00c
	.equ P_PARKED,     0x010
	.equ P_RELEASE,    0x014
	.equ P_PARAM_PA,   0x018
	.equ P_TABLE_PA,   0x01c
	.equ P_CODE_PA,    0x020
	.equ P_CODE_VA,    0x024
	.equ P_GICD_VA,    0x028
	.equ P_CLOCK_IRQ,  0x02c
	.equ P_ENTRY,      0x030
	.equ P_MACH,       0x034
	.equ P_ATAGS,      0x038
	.equ P_CRUMB_PA,   0x03c
	.equ P_GICD,       0x040
	.equ P_GICC,       0x044
	.equ P_IRQ1,       0x048
	.equ P_TIMEOUT,    0x04c
	.equ P_NRANGE,     0x050
	.equ P_RANGE,      0x054	@ 8 x (pa, len): our buffers, lines invalidated
	.equ P_NCOPY,      0x094
	.equ P_COPY,       0x098	@ 8 x (src pa, dst pa, len, sum)
	.equ P_NWRITE,     0x118
	.equ P_WRITE,      0x11c	@ 8 x (pa, value)
	.equ P_RESET_AT,   0x15c	@ progress value at which to reset the phone (0: never)
	.equ P_PSHOLD,     0x160	@ PS_HOLD control register: writing 0 resets the phone
	.equ P_WDT0,       0x164	@ apps watchdog (core 0): RST +0, EN +8, BARK +0x14, BITE +0x24
	.equ P_FB,         0x168	@ framebuffer for the test picture (0: no test picture)
	.equ P_END,        0x16c

	.equ MAGIC,        0x444c4c43	@ "CLLD"

	.equ PARK_ENTERED,  1
	.equ PARK_SWITCHED, 2
	.equ PARK_DONE,     3

	.equ SCTLR_M,      (1 << 0)
	.equ SCTLR_C,      (1 << 2)
	.equ SCTLR_Z,      (1 << 11)
	.equ SCTLR_I,      (1 << 12)
	.equ SCTLR_TRE,    (1 << 28)

	.equ GICD_ISPENDR,   0x200
	.equ GICD_ICACTIVER, 0x380
	.equ GICD_ITARGETSR, 0x800
	.equ GICC_EOIR,      0x010

@ progress word: r4 = parameter block (physical), clobbers r0, r1 (and lr if it resets)
	.macro crumb val
	movw	r0, #(\val & 0xffff)
	movt	r0, #(\val >> 16)
	str	r0, [r4, #P_PROGRESS]
	ldr	r1, [r4, #P_CRUMB_PA]
	cmp	r1, #0
	strne	r0, [r1]
	dsb
	ldr	r1, [r4, #P_RESET_AT]
	cmp	r1, r0
	bleq	reset_now
	.endm

@ MMU, caches and branch prediction off, then drop instruction cache, predictor and TLB
	.macro mmu_off
	mrc	p15, 0, r0, c1, c0, 0
	bic	r0, r0, #SCTLR_M
	bic	r0, r0, #SCTLR_C
	bic	r0, r0, #SCTLR_I
	bic	r0, r0, #SCTLR_Z
	mcr	p15, 0, r0, c1, c0, 0
	isb
	mov	r0, #0
	mcr	p15, 0, r0, c7, c5, 0	@ ICIALLU
	mcr	p15, 0, r0, c7, c5, 6	@ BPIALL
	mcr	p15, 0, r0, c8, c7, 0	@ TLBIALL
	dsb
	isb
	.endm

	.global code_start
code_start:

@ ---------------------------------------------------------------------------------
@ Switch this core to our first-level table. r5 = table (physical, 16 KiB aligned).
@ Called while still on QNX's tables, from code mapped in both tables at the same
@ address, so it must stay within one page and use no literal pool. Clobbers r0.
@ ---------------------------------------------------------------------------------
	.balign 64
switch_table:
	movw	r0, #0x5555
	movt	r0, #0x5555
	mcr	p15, 0, r0, c3, c0, 0	@ DACR: every domain client
	mov	r0, #0
	mcr	p15, 0, r0, c2, c0, 2	@ TTBCR = 0: TTBR0 for all addresses
	mcr	p15, 0, r5, c2, c0, 0	@ TTBR0 = our table, non-cacheable walks
	mrc	p15, 0, r0, c1, c0, 0
	bic	r0, r0, #SCTLR_TRE	@ no TEX remap: our descriptors mean what they say
	mcr	p15, 0, r0, c1, c0, 0
	isb
	mov	r0, #0
	mcr	p15, 0, r0, c8, c7, 0	@ TLBIALL
	mcr	p15, 0, r0, c7, c5, 6	@ BPIALL
	dsb
	isb
	bx	lr

@ ---------------------------------------------------------------------------------
@ core 0: clock interrupt handler. r0 = parameter block (QNX virtual address); r1 is
@ QNX's attach id, not the GIC number (that one is P_CLOCK_IRQ). Returns 0 (no event)
@ unless this is core 0 and P_GO is 1.
@ ---------------------------------------------------------------------------------
	.balign 64
	.global cpu0_entry
cpu0_entry:
	mrc	p15, 0, r2, c0, c0, 5	@ MPIDR
	ands	r2, r2, #3
	bne	1f
	ldr	r2, [r0, #P_MAGIC]
	movw	r3, #(MAGIC & 0xffff)
	movt	r3, #(MAGIC >> 16)
	cmp	r2, r3
	bne	1f
	ldr	r2, [r0, #P_GO]
	cmp	r2, #1
	beq	2f
1:	mov	r0, #0
	bx	lr
2:	cpsid	aif
	mov	r2, #0x100
	str	r2, [r0, #P_PROGRESS]

	@ send GIC 47 (P_IRQ1) to core 1 now, through QNX's mapping of the distributor
	ldr	r8, [r0, #P_GICD_VA]
	ldr	r9, [r0, #P_IRQ1]
	add	r2, r8, #GICD_ITARGETSR
	mov	r3, #2
	strb	r3, [r2, r9]		@ target: core 1
	lsr	r2, r9, #5
	and	r3, r9, #31
	mov	r10, #1
	lsl	r10, r10, r3
	add	r2, r8, r2, lsl #2
	dsb
	str	r10, [r2, #GICD_ISPENDR]	@ pending
	dsb

	ldr	r5, [r0, #P_TABLE_PA]
	ldr	r6, [r0, #P_CODE_PA]
	ldr	r7, [r0, #P_CODE_VA]
	ldr	r4, [r0, #P_PARAM_PA]	@ r4 = parameter block, physical, from here on
	bl	switch_table
	adr	r0, cpu0_phys		@ same code at its physical address
	sub	r0, r0, r7
	add	r0, r0, r6
	bx	r0

cpu0_phys:
	crumb	0x101
	bl	invalidate_ranges
	crumb	0x102

	@ wait for core 1 to be parked
	ldr	r10, [r4, #P_TIMEOUT]
3:	ldr	r0, [r4, #P_PARKED]
	cmp	r0, #PARK_DONE
	beq	4f
	subs	r10, r10, #1
	bne	3b
	crumb	0xe01
	b	halt
4:	crumb	0x103

	@ complete the clock interrupt on this core, then turn the distributor off
	ldr	r8, [r4, #P_GICD]
	ldr	r0, [r4, #P_GICC]
	ldr	r1, [r4, #P_CLOCK_IRQ]
	str	r1, [r0, #GICC_EOIR]
	lsr	r2, r1, #5
	and	r3, r1, #31
	mov	r0, #1
	lsl	r0, r0, r3
	add	r2, r8, r2, lsl #2
	str	r0, [r2, #GICD_ICACTIVER]
	mov	r0, #0
	str	r0, [r8]		@ GICD_CTLR = 0
	dsb
	crumb	0x104

	mov	r0, #0			@ clean and invalidate
	mov	r1, #7			@ every level up to the point of coherency
	bl	dcache_setway
	crumb	0x105

	mmu_off
	crumb	0x106

	@ register writes, e.g. stop a bus master
	ldr	r6, [r4, #P_NWRITE]
	add	r7, r4, #P_WRITE
5:	subs	r6, r6, #1
	bmi	6f
	ldr	r0, [r7], #4
	ldr	r1, [r7], #4
	str	r1, [r0]
	dsb
	b	5b
6:	crumb	0x107

	@ copies, each checked against its sum
	ldr	r6, [r4, #P_NCOPY]
	add	r7, r4, #P_COPY
7:	subs	r6, r6, #1
	bmi	10f
	ldm	r7!, {r0, r1, r2, r3}	@ source, destination, length, sum
	mov	r9, r1
	mov	r10, r2
8:	ldr	r11, [r0], #4
	str	r11, [r1], #4
	subs	r2, r2, #4
	bgt	8b
	mov	r11, #0
9:	ldr	r12, [r9], #4
	add	r11, r11, r12
	subs	r10, r10, #4
	bgt	9b
	cmp	r11, r3
	beq	7b
	crumb	0xe02
	b	halt
10:	crumb	0x108

	ldr	r0, [r4, #P_FB]
	cmp	r0, #0
	blne	display_test

	mov	r0, #1			@ invalidate only: nothing cacheable was written since
	mov	r1, #7
	bl	dcache_setway
	mov	r0, #0
	mcr	p15, 0, r0, c7, c5, 0	@ ICIALLU
	mcr	p15, 0, r0, c7, c5, 6	@ BPIALL
	mcr	p15, 0, r0, c8, c7, 0	@ TLBIALL
	dsb
	isb
	crumb	0x109

	mov	r0, #0
	ldr	r1, [r4, #P_MACH]
	ldr	r2, [r4, #P_ATAGS]
	ldr	r3, [r4, #P_ENTRY]
	bx	r3

@ drop PS_HOLD, then make the apps watchdog bite within a millisecond
reset_now:
	ldr	r1, [r4, #P_PSHOLD]
	mov	r0, #0
	str	r0, [r1]
	dsb
	ldr	r1, [r4, #P_WDT0]
	cmp	r1, #0
	beq	halt
	mov	r0, #3
	str	r0, [r1, #0x24]		@ BITE_TIME: 3 ticks of 32 kHz
	mov	r0, #2
	str	r0, [r1, #0x14]		@ BARK_TIME
	mov	r0, #1
	str	r0, [r1]		@ RST: count from 0
	str	r0, [r1, #8]		@ EN
	dsb
halt:
	wfe
	b	halt

@ ---------------------------------------------------------------------------------
@ core 1: handler of GIC 47. r0 = parameter block (QNX virtual address). Returns 0 on
@ any other core (QNX may deliver a stale edge to core 0 when the handler is attached)
@ or when P_GO is not 1.
@ ---------------------------------------------------------------------------------
	.balign 64
	.global cpu1_entry
cpu1_entry:
	mrc	p15, 0, r2, c0, c0, 5	@ MPIDR
	and	r2, r2, #3
	cmp	r2, #1
	bne	1f
	ldr	r2, [r0, #P_MAGIC]
	movw	r3, #(MAGIC & 0xffff)
	movt	r3, #(MAGIC >> 16)
	cmp	r2, r3
	bne	1f
	ldr	r2, [r0, #P_GO]
	cmp	r2, #1
	beq	2f
1:	mov	r0, #0
	bx	lr
2:	cpsid	aif
	mov	r2, #PARK_ENTERED
	str	r2, [r0, #P_PARKED]
	ldr	r5, [r0, #P_TABLE_PA]
	ldr	r6, [r0, #P_CODE_PA]
	ldr	r7, [r0, #P_CODE_VA]
	ldr	r4, [r0, #P_PARAM_PA]
	bl	switch_table
	adr	r0, cpu1_phys
	sub	r0, r0, r7
	add	r0, r0, r6
	bx	r0

cpu1_phys:
	mov	r0, #PARK_SWITCHED
	str	r0, [r4, #P_PARKED]
	ldr	r0, [r4, #P_GICC]	@ complete GIC 47 on this core
	ldr	r1, [r4, #P_IRQ1]
	str	r1, [r0, #GICC_EOIR]
	dsb
	bl	invalidate_ranges
	mov	r0, #0			@ clean and invalidate
	mov	r1, #1			@ this core's L1 only; core 0 does L2
	bl	dcache_setway
	mmu_off
	mov	r0, #PARK_DONE
	str	r0, [r4, #P_PARKED]
	dsb
	sev
park:
	wfe
	ldr	r0, [r4, #P_RELEASE]
	cmp	r0, #0
	beq	park
	bx	r0

@ ---------------------------------------------------------------------------------
@ Invalidate, without writing back, the data cache lines of our buffers (P_RANGE, by
@ physical address through the 1:1 mapping). r4 = parameter block. Clobbers r0-r3,
@ r8-r10.
@ ---------------------------------------------------------------------------------
invalidate_ranges:
	mrc	p15, 0, r0, c0, c0, 1	@ CTR
	ubfx	r0, r0, #16, #4		@ DminLine: log2 of words
	mov	r1, #4
	lsl	r1, r1, r0		@ line size in bytes
	sub	r3, r1, #1
	ldr	r8, [r4, #P_NRANGE]
	add	r9, r4, #P_RANGE
1:	subs	r8, r8, #1
	bmi	3f
	ldr	r0, [r9], #4		@ start
	ldr	r2, [r9], #4		@ length
	add	r2, r0, r2		@ end
	bic	r0, r0, r3
2:	mcr	p15, 0, r0, c7, c6, 1	@ DCIMVAC
	add	r0, r0, r1
	cmp	r0, r2
	blo	2b
	b	1b
3:	dsb
	bx	lr

@ ---------------------------------------------------------------------------------
@ Data cache maintenance by set/way. r0 = 0: clean and invalidate (DCCISW),
@ r0 = 1: invalidate (DCISW). r1 = highest number of levels to do. Levels without a
@ data cache are skipped; the loop stops at the level of coherency.
@ Clobbers r0-r3, r5, r7-r12. Keeps r4 and lr.
@ ---------------------------------------------------------------------------------
dcache_setway:
	mov	r12, r0
	mrc	p15, 1, r0, c0, c0, 1	@ CLIDR
	ubfx	r3, r0, #24, #3		@ level of coherency
	cmp	r3, r1
	movhi	r3, r1
	lsl	r3, r3, #1		@ stop at 2 * levels
	mov	r10, #0			@ 2 * current level
1:	cmp	r10, r3
	bge	5f
	add	r2, r10, r10, lsr #1	@ 3 * level
	lsr	r1, r0, r2
	and	r1, r1, #7		@ cache type at this level
	cmp	r1, #2
	blt	4f			@ no data or unified cache here
	mcr	p15, 2, r10, c0, c0, 0	@ CSSELR: this level, data
	isb
	mrc	p15, 1, r1, c0, c0, 0	@ CCSIDR
	and	r2, r1, #7
	add	r2, r2, #4		@ log2 of the line length in bytes
	movw	r5, #0x3ff
	and	r5, r5, r1, lsr #3	@ highest way
	clz	r9, r5			@ way field position
	movw	r7, #0x7fff
	and	r7, r7, r1, lsr #13	@ highest set
2:	mov	r8, r5
3:	lsl	r11, r8, r9
	orr	r11, r11, r10
	orr	r11, r11, r7, lsl r2
	cmp	r12, #0
	mcreq	p15, 0, r11, c7, c14, 2	@ DCCISW
	mcrne	p15, 0, r11, c7, c6, 2	@ DCISW
	subs	r8, r8, #1
	bge	3b
	subs	r7, r7, #1
	bge	2b
4:	add	r10, r10, #2
	b	1b
5:	mov	r10, #0
	mcr	p15, 2, r10, c0, c0, 0	@ CSSELR back to level 1
	dsb
	isb
	bx	lr

@ ---------------------------------------------------------------------------------
@ Test picture on the panel (MMU off, physical addresses). r4 = parameter block.
@ Clobbers r0-r3, r5-r12. Values: docs/hardware/display.md, tools/phase1/dsiprobe.py.
@ ---------------------------------------------------------------------------------
	.equ MMSS_CC_HI,   0x0400
	.equ DSI1_HI,      0x0470
	.equ MDP_HI,       0x0510
	.equ MDP_RGB1_HI,  0x0514
	.equ SMMU_MDP0_HI, 0x0750
	.equ FB_W,         720
	.equ FB_H,         720
	.equ FB_STRIDE,    2944

@ [rb + off] |= bits; clobbers r0, r1
	.macro setbits rb, off, bits
	ldr	r0, [\rb, #\off]
	movw	r1, #(\bits & 0xffff)
	movt	r1, #(\bits >> 16)
	orr	r0, r0, r1
	str	r0, [\rb, #\off]
	.endm

display_test:
	mov	r12, lr
	movw	r5, #0
	movt	r5, #MMSS_CC_HI
	ldr	r0, [r5, #0x190]	@ MDP power switch
	tst	r0, #0x100
	bne	1f
	crumb	0xe03
	bx	r12
1:	setbits	r5, 0x008, ((1 << 9) | (1 << 10) | (1 << 15) | (1 << 18))	@ DSI, MDP, SMMU AHB
	setbits	r5, 0x018, (1 << 23)	@ mdp_axi_clk
	setbits	r5, 0x0c0, 0x25		@ mdp_clk
	setbits	r5, 0x058, 0x40		@ mdp_vsync_clk
	dsb
	crumb	0x110

	movw	r6, #0
	movt	r6, #DSI1_HI
	ldr	r0, [r6, #0x280]	@ PLL status
	tst	r0, #1
	bne	3f
	adr	r7, dsi_pll_values	@ control 1-19
	add	r8, r6, #0x204
	mov	r9, #19
2:	ldr	r0, [r7], #4
	str	r0, [r8], #4
	subs	r9, r9, #1
	bne	2b
	dsb
	mov	r0, #1
	str	r0, [r6, #0x200]	@ control 0: PLL on
	dsb
	movw	r9, #0
	movt	r9, #0x0100
21:	ldr	r0, [r6, #0x280]
	tst	r0, #1
	bne	3f
	subs	r9, r9, #1
	bne	21b
	crumb	0xe04
	bx	r12
3:	crumb	0x111
	setbits	r5, 0x130, 0x25		@ DSI pixel clock
	setbits	r5, 0x04c, 0x05		@ DSI core clock
	setbits	r5, 0x090, 0x05		@ DSI byte clock
	setbits	r5, 0x0cc, 0x05		@ DSI escape clock
	dsb

	movw	r6, #0			@ MDP SMMU contexts 0 and 1 of both SMMUs: bypass
	movt	r6, #SMMU_MDP0_HI
	mov	r9, #2
4:	ldr	r0, [r6]
	bic	r0, r0, #1
	str	r0, [r6]
	add	r7, r6, #0x1000
	ldr	r0, [r7]
	bic	r0, r0, #1
	str	r0, [r7]
	add	r6, r6, #0x100000
	subs	r9, r9, #1
	bne	4b
	dsb
	crumb	0x112

	ldr	r6, [r4, #P_FB]		@ four bands
	adr	r7, band_colors
	movw	r2, #FB_STRIDE
	mov	r8, #0
5:	mov	r0, #0
	cmp	r8, #(FB_H / 4)
	addhs	r0, r0, #1
	cmp	r8, #(FB_H / 2)
	addhs	r0, r0, #1
	cmp	r8, #(3 * FB_H / 4)
	addhs	r0, r0, #1
	ldr	r1, [r7, r0, lsl #2]
	mul	r3, r8, r2
	add	r3, r6, r3
	movw	r9, #FB_W
6:	str	r1, [r3], #4
	subs	r9, r9, #1
	bne	6b
	add	r8, r8, #1
	cmp	r8, #FB_H
	blo	5b
	dsb

	movw	r6, #0			@ pipe RGB1 on our buffer, BB10's format
	movt	r6, #MDP_RGB1_HI
	movw	r0, #FB_W
	movt	r0, #FB_H
	str	r0, [r6, #0x00]		@ source size
	str	r0, [r6, #0x08]		@ destination size
	mov	r0, #0
	str	r0, [r6, #0x04]
	str	r0, [r6, #0x0c]
	ldr	r0, [r4, #P_FB]
	str	r0, [r6, #0x10]		@ SRCP0
	movw	r0, #FB_STRIDE
	str	r0, [r6, #0x40]
	movw	r0, #0x67ff
	movt	r0, #0x0002
	str	r0, [r6, #0x50]		@ format: 32 bpp, alpha, tight
	movw	r0, #0x0001
	movt	r0, #0x0302
	str	r0, [r6, #0x54]		@ unpack: B, G, R, A
	dsb

	movw	r6, #0			@ send overlay 0 and wait for it
	movt	r6, #MDP_HI
	mov	r0, #1
	str	r0, [r6, #0x58]		@ clear "overlay 0 done"
	dsb
	mov	r0, #0
	str	r0, [r6, #0x04]		@ overlay 0 start
	dsb
	crumb	0x113
	movw	r9, #0
	movt	r9, #0x0100
7:	ldr	r0, [r6, #0x54]
	tst	r0, #1
	bne	8f
	subs	r9, r9, #1
	bne	7b
	crumb	0xe05
	bx	r12
8:	crumb	0x114
	bx	r12

	.balign 4
dsi_pll_values:				@ DSI PLL control 1-19 while BB10's PLL runs
	.word	0xd9, 0x71, 0xda, 0x00, 0x40, 0x03, 0x62, 0x41, 0x0f, 0x07
	.word	0x00, 0x1a, 0x00, 0x00, 0x02, 0x00, 0x20, 0x00, 0x01
band_colors:				@ 0xAARRGGBB: red, green, blue, white
	.word	0xffff0000, 0xff00ff00, 0xff0000ff, 0xffffffff

	.global code_end
code_end:
