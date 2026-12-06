; SPDX-License-Identifier: Apache-2.0
; Philips I2S Stereo Digital Audio Master (1.00 MHz BCLK, 8-bit Left TX0 + 8-bit Right TX1)
; on unchanged frozen v0.1.0 (od128-sram-v1).
;
; Pin map:
;   uio[0] = SD    (serial audio data, push-pull TX, MSB-first, updated on falling BCLK)
;   uio[1] = RX    (unused RX pin, kept released input)
;   uio[2] = BCLK  (1.00 MHz bit clock at 50 MHz: HALF = 25 clocks = 500 ns per half-period)
;   uio[3] = LRCLK / WS (0 = Left channel TX0, 1 = Right channel TX1; transitions 1 BCLK before MSB)
;
; Philips I2S framing:
;   1. Preamble edge drives LRCLK 1->0 on falling BCLK with SD=0 (exact 1-BCLK Philips MSB delay).
;   2. Next 7 BCLK periods shift TX0[7..1] with LRCLK=0 (Left channel).
;   3. On TX0[0] (Left LSB) falling BCLK, LRCLK transitions 0->1 (announcing Right channel 1 BCLK early).
;   4. Next 7 BCLK periods shift TX1[7..1] with LRCLK=1 (Right channel).
;   5. On TX1[0] (Right LSB) falling BCLK, LRCLK transitions 1->0 (frame boundary).
;   6. Clean BCLK=0 park, release all outputs (oe=0x00), HALT.
.target od128-sram-v1
.const HALF 25
.const PIN_BCLK 0x04
.const PIN_WS 0x08
.const CTRL_MASK 0x0c
.data TX0 0xa5
.data TX1 0x3c
.idle 0x00

entry:
    ; Start with WS=1, BCLK=0, SD=0 for one half-period so WS 1->0 edge is crisp
    SET mask=0x0d value=PIN_WS oe=0x0d
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_WS|PIN_BCLK oe=CTRL_MASK
    WAIT cycles=HALF-2
    ; Philips I2S 1-BCLK delay slot: falling BCLK flips WS 1->0 (Left channel announced), SD=0
    SET mask=0x0d value=0x00 oe=0x0d
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_BCLK oe=CTRL_MASK
    WAIT cycles=HALF-3
    ; Left channel MSB..bit1 (7 bits) with WS=0 (LOOP takes 1 cycle -> preceding WAIT was HALF-3)
    LOOP count=7 end=left_hi_done
    DRIVE tx=0 rx=1 order=msb mask=CTRL_MASK value=0x00 payload=TX0
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_BCLK oe=CTRL_MASK
    SAMPLE tx=0 rx=1 order=msb delay=HALF-2
left_hi_done:
    ; Left channel LSB (TX0[0]): simultaneously flip WS 0->1 on falling BCLK (1 BCLK before Right MSB!)
    DRIVE tx=0 rx=1 order=msb mask=CTRL_MASK value=PIN_WS payload=TX0
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_WS|PIN_BCLK oe=CTRL_MASK
    SAMPLE tx=0 rx=1 order=msb delay=HALF-3
    ; Right channel MSB..bit1 (7 bits) with WS=1 (preceding SAMPLE delay HALF-3 accounts for 1-clk LOOP)
    LOOP count=7 end=right_hi_done
    DRIVE tx=0 rx=1 order=msb mask=CTRL_MASK value=PIN_WS payload=TX1
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_WS|PIN_BCLK oe=CTRL_MASK
    SAMPLE tx=0 rx=1 order=msb delay=HALF-2
right_hi_done:
    ; Right channel LSB (TX1[0]): flip WS 1->0 on falling BCLK (exact stereo frame closure)
    DRIVE tx=0 rx=1 order=msb mask=CTRL_MASK value=0x00 payload=TX1
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_BCLK oe=CTRL_MASK
    SAMPLE tx=0 rx=1 order=msb delay=HALF-2
    ; Park BCLK=0 cleanly, then release all audio pins
    SET mask=0x0d value=0x00 oe=0x0d
    WAIT cycles=HALF-2
    SET mask=0x0d value=0x00 oe=0x00
    HALT
