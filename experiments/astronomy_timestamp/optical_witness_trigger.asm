; SPDX-License-Identifier: Apache-2.0
; G8 Track 2: Bounded GPS-1PPS & Shutter-Gated Optical Witness Trigger
; Target: frozen v1.0.0 od128-sram-v1 (interface 0x22, zero RTL edits)
;
; Inspired by SAAO SHOC (Coppejans et al. 2013) & SEXTA (Barry et al. 2015)
; optical LED timestamp injection. Demonstrates what IS representable on
; frozen v1.0.0 (bounded deterministic trigger-to-LED witness pulse timing
; with timeout alarms and reprogrammable 8-bit event tag) vs. what is
; UNSUPPORTED_BY_V1_ISA (UTC wall-clock timekeeping, continuous streaming
; capture, FITS parsing).
;
; Pin map (uio[7:0]):
;   uio[0] (out) = LED_FLASH_OUT    (3x optical calibration LED pulses, 10 clks HIGH / 10 clks LOW)
;   uio[1] (out) = WITNESS_ARMED    (HIGH while armed/executing; LOW before HALT)
;   uio[2] (out) = WITNESS_DONE     (4-clock completion strobe after witness burst)
;   uio[3] (out) = TIMEOUT_ALARM    (1x 8-clk pulse = PPS timeout; 2x 4-clk pulse = Shutter timeout)
;   uio[4] (out) = TAG_TX_OUT       (8-bit MSB-first serial witness ID from TX0, 8 clks/bit)
;   uio[5] (in)  = TAG_RX_UNUSED    (kept Hi-Z input for SHIFT_BURST partner)
;   uio[6] (in)  = SHUTTER_GATE_IN  (active-HIGH camera shutter-open gate)
;   uio[7] (in)  = GPS_1PPS_IN      (active-HIGH GPS 1PPS reference edge)
;
; Clock flow target: 50 MHz (20 ns/clock; not a fabricated Fmax claim).
.target od128-sram-v1
.const OUT_OE        0x1F
.const ALL_MASK      0xFF
.const BIT_LED       0x01
.const BIT_ARMED     0x02
.const BIT_DONE      0x04
.const BIT_ALARM     0x08
.const PPS_TIMEOUT   40
.const SHUTTER_TMO   20
.const LED_WAIT      8
.const TAG_PERIOD    8
.data TX0 0xA5
.data TX1 0x00
.idle 0x00

entry:
    ; Arm uio[4:0] outputs, keep uio[7:5] Hi-Z inputs, assert WITNESS_ARMED=1
    SET mask=ALL_MASK value=BIT_ARMED oe=OUT_OE
    ; Bounded wait for synchronized GPS_1PPS_IN (pin 7 HIGH)
    WAIT_PIN pin=7 level=1 timeout=PPS_TIMEOUT on_timeout=pps_timeout
    ; Bounded wait for synchronized SHUTTER_GATE_IN (pin 6 HIGH)
    WAIT_PIN pin=6 level=1 timeout=SHUTTER_TMO on_timeout=shutter_timeout
    ; Emit 3 zero-jitter optical LED fiducial flashes (10 clks HIGH, 10 clks LOW)
    LOOP count=3 end=flash_done
    SET mask=BIT_LED value=BIT_LED oe=BIT_LED
    WAIT cycles=LED_WAIT
    SET mask=BIT_LED value=0 oe=BIT_LED
    WAIT cycles=LED_WAIT
flash_done:
    ; Emit reprogrammable 8-bit witness event tag (TX0) MSB-first on uio[4]
    SHIFT_BURST tx=4 rx=5 order=msb period=TAG_PERIOD
    ; Clear WITNESS_ARMED and TAG_TX_OUT; pulse WITNESS_DONE HIGH for 4 clocks
    SET mask=OUT_OE value=BIT_DONE oe=OUT_OE
    WAIT cycles=2
    ; Release all shared pins cleanly and HALT
    SET mask=ALL_MASK value=0 oe=0
    HALT

pps_timeout:
    ; GPS 1PPS absent within bound: 1x 8-clock TIMEOUT_ALARM pulse (zero LED flash)
    SET mask=OUT_OE value=BIT_ALARM oe=OUT_OE
    WAIT cycles=6
    SET mask=ALL_MASK value=0 oe=0
    HALT

shutter_timeout:
    ; Shutter gate absent within bound: 2x 4-clock TIMEOUT_ALARM pulse (zero LED flash)
    SET mask=OUT_OE value=BIT_ALARM oe=OUT_OE
    WAIT cycles=2
    SET mask=OUT_OE value=0 oe=OUT_OE
    WAIT cycles=2
    SET mask=OUT_OE value=BIT_ALARM oe=OUT_OE
    WAIT cycles=2
    SET mask=ALL_MASK value=0 oe=0
    HALT
