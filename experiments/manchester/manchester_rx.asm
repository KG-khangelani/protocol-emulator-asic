; SPDX-License-Identifier: Apache-2.0
; Single-wire self-clocking G.E. Thomas Manchester receiver with per-bit CDR on frozen od128-sram-v1.
; Convention: bit 0 = LOW->HIGH mid-bit, bit 1 = HIGH->LOW mid-bit, MSB-first into rx_result.
; Nominal bit rate: 1.000 Mbit/s at 50 MHz (H = 25 clocks/half-bit); per-bit phase re-locking
; tracks transmitter drift across H = 21..29 clocks (+19.0% fast to -13.8% slow) with zero
; external clock wire, while catching missing mid-bit transitions (Manchester coding violations).
; Pin map:
;   uio[0] = dummy TX pin for open-drain SHIFT_STEP (TX0=0xff keeps uio_oe[0]=0 always)
;   uio[1] = MAN_RX (always released uio_oe[1]=0)
;   uio[3] = FRAME_OK status output (0x08)
;   uio[4] = FRAME_ERR status output (0x10)
.target od128-sram-v1
.const START_TIMEOUT 2000
.const SYNC1_TIMEOUT 38
.const SYNC_GUARD 12
.const SYNC2_TIMEOUT 52
.const FIRST_WAIT 34
.const BIT_WAIT 33
.const MID_TIMEOUT 24
.const STATUS_MASK 0x18
.const MARK_OK 0x08
.const MARK_ERR 0x10
.data TX0 0xff
.data TX1 0xff
.idle 0x00

entry:
    ; Release uio[0..1] (open-drain safe); clear FRAME_OK and FRAME_ERR
    SET mask=0x1b value=0x00 oe=STATUS_MASK
    ; Sync/SFD [1, 0]: wait rising start -> falling mid-bit -> guard -> rising SFD lock
    WAIT_PIN pin=1 level=1 timeout=START_TIMEOUT on_timeout=err_out
    WAIT_PIN pin=1 level=0 timeout=SYNC1_TIMEOUT on_timeout=err_out
    WAIT cycles=SYNC_GUARD
    WAIT_PIN pin=1 level=1 timeout=SYNC2_TIMEOUT on_timeout=err_out
    WAIT cycles=FIRST_WAIT

    ; Bit 7 (MSB): sample first-half level directly into shift register, then lock on mid-bit edge
    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b7_rise
    WAIT_PIN pin=1 level=0 timeout=MID_TIMEOUT on_timeout=err_out
    LOOP count=0 end=b7_wait
b7_rise:
    WAIT_PIN pin=1 level=1 timeout=MID_TIMEOUT on_timeout=err_out
b7_wait:
    WAIT cycles=BIT_WAIT

    ; Bit 6
    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b6_rise
    WAIT_PIN pin=1 level=0 timeout=MID_TIMEOUT on_timeout=err_out
    LOOP count=0 end=b6_wait
b6_rise:
    WAIT_PIN pin=1 level=1 timeout=MID_TIMEOUT on_timeout=err_out
b6_wait:
    WAIT cycles=BIT_WAIT

    ; Bit 5
    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b5_rise
    WAIT_PIN pin=1 level=0 timeout=MID_TIMEOUT on_timeout=err_out
    LOOP count=0 end=b5_wait
b5_rise:
    WAIT_PIN pin=1 level=1 timeout=MID_TIMEOUT on_timeout=err_out
b5_wait:
    WAIT cycles=BIT_WAIT

    ; Bit 4
    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b4_rise
    WAIT_PIN pin=1 level=0 timeout=MID_TIMEOUT on_timeout=err_out
    LOOP count=0 end=b4_wait
b4_rise:
    WAIT_PIN pin=1 level=1 timeout=MID_TIMEOUT on_timeout=err_out
b4_wait:
    WAIT cycles=BIT_WAIT

    ; Bit 3
    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b3_rise
    WAIT_PIN pin=1 level=0 timeout=MID_TIMEOUT on_timeout=err_out
    LOOP count=0 end=b3_wait
b3_rise:
    WAIT_PIN pin=1 level=1 timeout=MID_TIMEOUT on_timeout=err_out
b3_wait:
    WAIT cycles=BIT_WAIT

    ; Bit 2
    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b2_rise
    WAIT_PIN pin=1 level=0 timeout=MID_TIMEOUT on_timeout=err_out
    LOOP count=0 end=b2_wait
b2_rise:
    WAIT_PIN pin=1 level=1 timeout=MID_TIMEOUT on_timeout=err_out
b2_wait:
    WAIT cycles=BIT_WAIT

    ; Bit 1
    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b1_rise
    WAIT_PIN pin=1 level=0 timeout=MID_TIMEOUT on_timeout=err_out
    LOOP count=0 end=b1_wait
b1_rise:
    WAIT_PIN pin=1 level=1 timeout=MID_TIMEOUT on_timeout=err_out
b1_wait:
    WAIT cycles=BIT_WAIT

    ; Bit 0 (LSB): commits rx_result, then still validates final mid-bit transition before FRAME_OK
    SHIFT_STEP tx=0 rx=1 order=msb drive=open_drain payload=TX0
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=skip
    LOOP count=0 end=b0_rise
    WAIT_PIN pin=1 level=0 timeout=MID_TIMEOUT on_timeout=err_out
    LOOP count=0 end=ok_out
b0_rise:
    WAIT_PIN pin=1 level=1 timeout=MID_TIMEOUT on_timeout=err_out
ok_out:
    SET mask=STATUS_MASK value=MARK_OK oe=STATUS_MASK
    HALT
err_out:
    SET mask=STATUS_MASK value=MARK_ERR oe=STATUS_MASK
    HALT
