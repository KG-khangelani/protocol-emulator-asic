; SPDX-License-Identifier: Apache-2.0
; Externally clocked PS/2 device-to-host 11-bit frame receiver on od128-sram-v1.
; Pin map:
;   uio[0] = PS2_CLK (open-drain input, always released oe=0)
;   uio[1] = PS2_DATA (open-drain input, always released oe=0)
;   uio[2] = dummy TX pin for open-drain SHIFT_STEP (TX0=0xff keeps oe=0 always)
;   uio[3] = FRAME_OK status output (0x08)
;   uio[4] = PARITY_BIT sampled 9th bit output (0x10; host verifies odd parity)
;   uio[5] = FRAME_ERR status output (0x20; timeout, bad start, or bad stop)
; Timing at 50 MHz: CLK_TIMEOUT = 4000 clocks (80 us > 50 us max PS/2 half-period).
.target od128-sram-v1
.const START_TIMEOUT 8000
.const CLK_TIMEOUT 4000
.const STATUS_MASK 0x38
.const MARK_OK_PAR0 0x08
.const MARK_OK_PAR1 0x18
.const MARK_ERR 0x20
.data TX0 0xff
.data TX1 0xff
.idle 0x03

entry:
    ; Release CLK, DATA, and dummy TX; drive status pins low
    SET mask=0x3f value=0x00 oe=STATUS_MASK
    ; Bit 0 (Start bit): wait for falling CLK, confirm DATA == 0, wait for rising CLK
    WAIT_PIN pin=0 level=0 timeout=START_TIMEOUT on_timeout=err_out
    WAIT_PIN pin=1 level=0 timeout=0 on_timeout=err_out
    WAIT_PIN pin=0 level=1 timeout=CLK_TIMEOUT on_timeout=err_out
    ; Bits 1..8 (Data byte, LSB-first): sample DATA on each falling CLK into rx_result
    LOOP count=8 end=data_done
    WAIT_PIN pin=0 level=0 timeout=CLK_TIMEOUT on_timeout=err_out
    SHIFT_STEP tx=2 rx=1 order=lsb drive=open_drain payload=TX0
    WAIT_PIN pin=0 level=1 timeout=CLK_TIMEOUT on_timeout=err_out
data_done:
    ; Bit 9 (Parity bit): sample DATA on falling CLK and branch to record parity level
    WAIT_PIN pin=0 level=0 timeout=CLK_TIMEOUT on_timeout=err_out
    WAIT_PIN pin=1 level=1 timeout=0 on_timeout=par_zero
    ; Parity == 1 path: finish bit 9, then check Bit 10 (Stop bit == 1)
    WAIT_PIN pin=0 level=1 timeout=CLK_TIMEOUT on_timeout=err_out
    WAIT_PIN pin=0 level=0 timeout=CLK_TIMEOUT on_timeout=err_out
    WAIT_PIN pin=1 level=1 timeout=0 on_timeout=err_out
    WAIT_PIN pin=0 level=1 timeout=CLK_TIMEOUT on_timeout=err_out
    SET mask=STATUS_MASK value=MARK_OK_PAR1 oe=STATUS_MASK
    HALT
par_zero:
    ; Parity == 0 path: finish bit 9, then check Bit 10 (Stop bit == 1)
    WAIT_PIN pin=0 level=1 timeout=CLK_TIMEOUT on_timeout=err_out
    WAIT_PIN pin=0 level=0 timeout=CLK_TIMEOUT on_timeout=err_out
    WAIT_PIN pin=1 level=1 timeout=0 on_timeout=err_out
    WAIT_PIN pin=0 level=1 timeout=CLK_TIMEOUT on_timeout=err_out
    SET mask=STATUS_MASK value=MARK_OK_PAR0 oe=STATUS_MASK
    HALT
err_out:
    SET mask=STATUS_MASK value=MARK_ERR oe=STATUS_MASK
    HALT
