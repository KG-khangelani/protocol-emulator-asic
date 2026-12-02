; SPDX-License-Identifier: Apache-2.0
; WS2812B / NeoPixel 2-byte (16-bit) pulse-width-encoded NZR transmitter on od128-sram-v1.
; Pin map: uio[0] = DIN (push-pull TX), uio[1] = unused RX (released input).
; Timing at 50 MHz (20 ns/clock):
;   Bit 0: 20 clocks HIGH (400 ns) + 42 clocks LOW (840 ns) = 62 clocks (1,240 ns)
;   Bit 1: 40 clocks HIGH (800 ns) + 22 clocks LOW (440 ns) = 62 clocks (1,240 ns)
;   Reset latch: > 50 us LOW (2,600+ clocks) before releasing DIN.
.target od128-sram-v1
.const T0H_WAIT 18
.const BIT_WAIT 18
.const LOW_DELAY 20
.const RESET_WAIT 2599
.data TX0 0xa5
.data TX1 0x3c
.idle 0x00

entry:
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=8 end=byte0_end
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=T0H_WAIT
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=BIT_WAIT
    SET mask=0x01 value=0x00 oe=0x01
    SAMPLE tx=0 rx=1 order=msb delay=LOW_DELAY
byte0_end:
    LOOP count=8 end=byte1_end
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=T0H_WAIT
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX1
    WAIT cycles=BIT_WAIT
    SET mask=0x01 value=0x00 oe=0x01
    SAMPLE tx=0 rx=1 order=msb delay=LOW_DELAY
byte1_end:
    WAIT cycles=RESET_WAIT
    SET mask=0x01 value=0x00 oe=0x00
    HALT
