; SPDX-License-Identifier: Apache-2.0
; Self-clocking G.E. Thomas Manchester transmitter (1.000 Mbit/s @ 50 MHz) on frozen od128-sram-v1.
; Convention: bit 0 = LOW->HIGH mid-bit, bit 1 = HIGH->LOW mid-bit, MSB-first from TX0.
; Frame: idle LOW (12 clk) -> Sync/SFD bits [1, 0] (HIGH H, LOW 2H, HIGH H) ->
;        8 arbitrary Manchester data bits (TX0) -> return-to-idle LOW (H) -> release + HALT.
; Pin map:
;   uio[0] = MAN_TX (push-pull TX; released at HALT; bidirectional pad feeds uio_in[0] while oe=1)
;   uio[1] = unused RX pin (always released oe=0)
; Key ISA mechanism: combines non-destructive mid-shift WAIT_PIN(on_timeout=skip) outside LOOP,
; non-destructive LOOP(count=0) forward jumps, and bidirectional pad self-sensing (420 ns settling)
; to achieve exact 0-clock skew (H = 25 clocks / 500 ns per half-bit) for all TX0 in 0x00..0xFF.
.target od128-sram-v1
.const H 25
.const IDLE_LEAD 12
.data TX0 0xa5
.data TX1 0x00
.idle 0x00

entry:
    SET mask=0x01 value=0x00 oe=0x01
    WAIT cycles=IDLE_LEAD-2
    ; Sync bit 0 (1: HIGH H, LOW H) + Sync bit 1 (0: LOW H, HIGH H) -> HIGH H, LOW 2H, HIGH H
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=H-2
    SET mask=0x01 value=0x00 oe=0x01
    WAIT cycles=2*H-2
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=H-2

    ; Bit 7 (MSB of TX0)
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=H-4
    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b7_set1
    WAIT cycles=0
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=0 end=b7_merge
b7_set1:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=0
b7_merge:
    SAMPLE tx=0 rx=1 order=msb delay=H-3

    ; Bit 6
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=H-4
    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b6_set1
    WAIT cycles=0
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=0 end=b6_merge
b6_set1:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=0
b6_merge:
    SAMPLE tx=0 rx=1 order=msb delay=H-3

    ; Bit 5
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=H-4
    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b5_set1
    WAIT cycles=0
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=0 end=b5_merge
b5_set1:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=0
b5_merge:
    SAMPLE tx=0 rx=1 order=msb delay=H-3

    ; Bit 4
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=H-4
    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b4_set1
    WAIT cycles=0
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=0 end=b4_merge
b4_set1:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=0
b4_merge:
    SAMPLE tx=0 rx=1 order=msb delay=H-3

    ; Bit 3
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=H-4
    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b3_set1
    WAIT cycles=0
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=0 end=b3_merge
b3_set1:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=0
b3_merge:
    SAMPLE tx=0 rx=1 order=msb delay=H-3

    ; Bit 2
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=H-4
    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b2_set1
    WAIT cycles=0
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=0 end=b2_merge
b2_set1:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=0
b2_merge:
    SAMPLE tx=0 rx=1 order=msb delay=H-3

    ; Bit 1
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=H-4
    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b1_set1
    WAIT cycles=0
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=0 end=b1_merge
b1_set1:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=0
b1_merge:
    SAMPLE tx=0 rx=1 order=msb delay=H-3

    ; Bit 0 (LSB of TX0)
    DRIVE tx=0 rx=1 order=msb mask=0x00 value=0x00 payload=TX0
    WAIT cycles=H-4
    WAIT_PIN pin=0 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b0_set1
    WAIT cycles=0
    SET mask=0x01 value=0x00 oe=0x01
    LOOP count=0 end=b0_merge
b0_set1:
    SET mask=0x01 value=0x01 oe=0x01
    WAIT cycles=0
b0_merge:
    SAMPLE tx=0 rx=1 order=msb delay=H-3

    ; Return to idle LOW for H clocks, release MAN_TX cleanly, and HALT
    SET mask=0x01 value=0x00 oe=0x01
    WAIT cycles=H-2
    SET mask=0x01 value=0x00 oe=0x00
    HALT
