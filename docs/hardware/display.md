# Display

Phone: Classic SQC100-1, OS 10.3.3.3216. Date: 2026-12-06.
Sources: `tools/phase1/fbprobe.sh`, read-only, raw output in
[results/fbprobe-sqc100-1-10.3.3.3216.txt](../../results/fbprobe-sqc100-1-10.3.3.3216.txt);
BB10's hardware address table (`/proc/boot/libhwio_asic_8960.so`, `HWIOBaseMap`); BB10's
system log. The meaning of each register comes from the MSM8960 kernel
(`drivers/video/msm/mdp4*.c`, `mipi_dsi_host.c`, `arch/arm/mach-msm/clock-8960.c`,
`footswitch-8x60.c`, `include/mach/iommu_hw-8xxx.h`). All rows are **verified** unless marked.

## Blocks

| Block | Physical address | Source |
|---|---|---|
| MMSS clock controller (MMSS_CC) | 0x04000000 | HWIO table |
| MIPI DSI 1 | 0x04700000 | HWIO table |
| MDP 4 (display processor) | 0x05100000 | HWIO table |
| SMMU of MDP port 0 / port 1 | 0x07500000 / 0x07600000 | HWIO table |

## Panel and link

- 720x720. BB10's display driver (`librim_msm_lcd.so.1`, log tag `lcdif`) reports
  `panelId=0x310F`, and skips the panel init when the bootloader's splash is still active.
- **DSI command mode**: `DSI_CTRL` = 0x30000135 (enabled, command mode, data lanes 0 and 1,
  clock lane; bits 28-29 not used by the Linux driver), and MDP's `DISP_INTF_SEL` = 0x8a
  (bit 7: primary output is DSI command mode). The panel keeps the picture in its own
  memory; MDP only sends a frame when BB10 has a new one.
- Standard DCS commands for frame data (DSI +0x40 = 0x00013c2c: write_memory_start 0x2c,
  write_memory_continue 0x3c).

## What is on the screen

One layer, on MDP pipe RGB1. The other pipes hold a 32x32 placeholder with no buffer.

| | Value | Meaning |
|---|---|---|
| Size | 720x720 at 0,0 | source and destination |
| Stride | 2944 bytes | 720 x 4 rounded up to 128 |
| Format | 0x000267ff | 32 bpp, 8 bits per channel, alpha on, tight unpack |
| Unpack pattern | 0x03020001 | bytes in memory B, G, R, A (Linux fbdev: `a8r8g8b8`) |
| Overlay 0 | ROI 720x720, direct out | blended straight into DMA_P, no write-back |
| Buffer | 0x01c00000, later 0x01400000 | I/O virtual addresses: BB10 flips between buffers |

MDP reads memory through its SMMU. All four MDP contexts (two per SMMU) are on
(`SCTLR` 0x3) with the same page table (`TTBR0` 0x81ef8020, `TTBCR` 0). Walking it:
I/O address 0x01400000 is physical **0x8F000000**, one contiguous run of 0x206000 bytes.
That lies in the 11 MiB QNX RAM block 0x8EC00000-0x8F6FFFFF of the
[RAM map](ram-map.md). The page table itself sits in ordinary QNX RAM.

## Power while the screen is on

With a still picture BB10 switches MDP and the DSI link clocks off, and the panel goes on
showing the picture from its own memory. MDP registers then read 0x00004000 everywhere (no
bus hang on this phone, but no real values either). They are only readable while something
moves on the screen.

| MMSS_CC register | Still | Moving (two runs) | Bits that change |
|---|---|---|---|
| AHB_EN (+0x008) | 0xd5000002 | 0xd500840a, 0xd508840e | 10 mdp_p_clk, 15 smmu_p_clk, 3, 2, 19 |
| MAXI_EN (+0x018) | 0x040007f9 | 0x058007f9, 0x050007f9 | 23 mdp_axi_clk, 24 |
| MISC_CC (+0x058) | 0 | 0x40 | 6 mdp_vsync_clk |
| MDP_CC (+0x0c0) | 0x80ff0880 | 0x80ff08a5 | 0 mdp_clk, 2 root, 5 |
| DSI1_BYTE_CC (+0x090) | 0x80ff0000 | 0x80ff0005, 0x80ff0000 | 0 byte clock, 2 root |
| DSI1_ESC_CC (+0x0cc) | 0 | 0x5, 0 | 0 escape clock, 2 root |
| MDP_GFS_CTL (+0x190) | 0x31f | 0x31f | MDP power switch stays on |

DSI's register clocks (AHB_EN bits 9 and 18) are on only now and then, in both states.
Not read yet: the DSI PLL and PHY, in either state.

## What it means for Linux

- Handing over with the display untouched leaves BB10's last picture on the panel.
- To show Linux's own framebuffer, the kernel (or the loader, just before the jump) has to:
  1. turn on the MDP and DSI clocks above, and make sure the DSI PLL runs;
  2. give MDP a buffer it can reach: BB10's SMMU page table is in RAM that Linux will reuse,
     so the plan is to put the MDP SMMU contexts in bypass (`SCTLR` bit 0 off) and write a
     physical address into RGB1's source register (+0x10);
  3. start a frame transfer each time the picture changes, or at a fixed rate: write 0 to
     MDP + 0x0004 (overlay 0 start), as the MSM8960 driver does for DSI command mode
     (`mdp_pipe_kickoff`, `MDP_OVERLAY0_TERM`).
- simplefb then describes that buffer: `classicfb=<phys>,720x720,2944,a8r8g8b8`.
