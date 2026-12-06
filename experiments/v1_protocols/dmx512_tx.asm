; SPDX-License-Identifier: Apache-2.0
; ANSI E1.11 DMX512-A Stage Lighting Frame Transmitter (250.000 kbaud, 8N2)
; on unchanged frozen v0.1.0 (od128-sram-v1).
;
; Pin map:
;   uio[0] = DMX_TX (push-pull serial output, idle HIGH / Mark; feeds RS-485 transceiver)
;   uio[1] = unused RX pin (kept released input)
;
; Timing at 50 MHz (20 ns/clock):
;   Bit period  = 200 clocks (4.000 us -> exact 250.000 kbaud, 0.000% baud error)
;   Idle Mark   = 200 clocks (4.00 us)
;   BREAK       = 4,600 clocks (92.00 us; ANSI E1.11 minimum = 92 us)
;   MAB         = 600 clocks (12.00 us; ANSI E1.11 minimum = 12 us)
;   Slot 0      = Null Start Code 0x00 (1 start + 8 zero data bits = 1,800 clks LOW + 400 clks 2 stop HIGH)
;   Slot 1      = Arbitrary DMX Dimmer Channel 1 (TX0, LSB-first 8N2)
;   Slot 2      = Arbitrary DMX Dimmer Channel 2 (TX1, LSB-first 8N2)
.target od128-sram-v1
.const BIT_CLKS 200
.const BREAK_CLKS 4600
.const MAB_CLKS 600
.const NULL_DATA_CLKS 1800
.const STOP2_CLKS 400
.data TX0 0xc8
.data TX1 0x40
.idle 0x01

entry:
    ; Idle Mark-Before-Break (200 clks HIGH = 4.00 us)
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=BIT_CLKS-2
    ; DMX512-A BREAK (4,600 clks LOW = 92.00 us)
    SET mask=0x01 value=0x00 oe=0x01
    WAIT cycles=BREAK_CLKS-2
    ; Mark-After-Break / MAB (600 clks HIGH = 12.00 us)
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=MAB_CLKS-2
    ; Slot 0: Null Start Code (0x00) = 1 start bit + 8 zero bits LOW (1,800 clks) + 2 stop bits HIGH (400 clks)
    SET mask=0x01 value=0x00 oe=0x01
    WAIT cycles=NULL_DATA_CLKS-2
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=STOP2_CLKS-3
    ; Loop takes 1 clk (keeping Mark HIGH -> total 400 clks stop2), then emits Slot 1 (TX0) and Slot 2 (TX1)
    LOOP count=2 end=slots_done
    SET mask=0x01 value=0x00 oe=0x01
    WAIT cycles=BIT_CLKS-2
    SHIFT_BURST tx=0 rx=1 order=lsb period=BIT_CLKS
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=STOP2_CLKS-2
slots_done:
    SET mask=0x01 value=0x01 oe=0x00
    HALT
