; SPDX-License-Identifier: Apache-2.0
; IEEE 1149.1 JTAG TAP master: Reset -> Idle -> Shift-IR (TX0) -> Update-IR ->
; Shift-DR (TX1, capturing TDO into rx_result) -> Update-DR -> Run-Test/Idle.
; Pin map: uio[0] = TDI (TX), uio[1] = TDO (RX), uio[2] = TCK, uio[3] = TMS.
; Timing at 50 MHz: HALF = 25 clocks (500 ns half-period, 1 MHz TCK).
; DRIVE updates TDI, TCK=0, and TMS atomically on the falling edge; SAMPLE
; captures synchronized TDO while TCK=1 before the next falling edge.
.target od128-sram-v1
.const HALF 25
.const PIN_TCK 0x04
.const PIN_TMS 0x08
.const CTRL_MASK 0x0c
.data TX0 0x02
.data TX1 0xa5
.idle 0x00

entry:
    ; Drive TCK=0, TMS=1, TDI=0 (release TDO)
    SET mask=0x0f value=0x08 oe=0x0d
    ; 5 rising TCK edges with TMS=1 -> Test-Logic-Reset from any TAP state
    LOOP count=5 end=tlr_done
    SET mask=CTRL_MASK value=PIN_TMS oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TMS|PIN_TCK oe=CTRL_MASK
    WAIT cycles=HALF-2
tlr_done:
    ; TMS=0 -> Run-Test/Idle
    SET mask=CTRL_MASK value=0x00 oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TCK oe=CTRL_MASK
    WAIT cycles=HALF-2
    ; TMS=1,1 -> Select-DR-Scan -> Select-IR-Scan
    LOOP count=2 end=sel_ir_done
    SET mask=CTRL_MASK value=PIN_TMS oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TMS|PIN_TCK oe=CTRL_MASK
    WAIT cycles=HALF-2
sel_ir_done:
    ; TMS=0,0 -> Capture-IR -> Shift-IR
    LOOP count=2 end=cap_ir_done
    SET mask=CTRL_MASK value=0x00 oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TCK oe=CTRL_MASK
    WAIT cycles=HALF-2
cap_ir_done:
    ; Shift IR bits 0..6 (LSB-first) with TMS=0
    LOOP count=7 end=ir_lo_done
    DRIVE tx=0 rx=1 order=lsb mask=CTRL_MASK value=0x00 payload=TX0
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TCK oe=CTRL_MASK
    SAMPLE tx=0 rx=1 order=lsb delay=HALF-2
ir_lo_done:
    ; Shift IR bit 7 with TMS=1 -> Exit1-IR simultaneously
    DRIVE tx=0 rx=1 order=lsb mask=CTRL_MASK value=PIN_TMS payload=TX0
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TMS|PIN_TCK oe=CTRL_MASK
    SAMPLE tx=0 rx=1 order=lsb delay=HALF-2
    ; TMS=1,1 -> Update-IR -> Select-DR-Scan
    LOOP count=2 end=sel_dr_done
    SET mask=CTRL_MASK value=PIN_TMS oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TMS|PIN_TCK oe=CTRL_MASK
    WAIT cycles=HALF-2
sel_dr_done:
    ; TMS=0,0 -> Capture-DR -> Shift-DR
    LOOP count=2 end=cap_dr_done
    SET mask=CTRL_MASK value=0x00 oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TCK oe=CTRL_MASK
    WAIT cycles=HALF-2
cap_dr_done:
    ; Shift DR bits 0..6 (LSB-first) with TMS=0
    LOOP count=7 end=dr_lo_done
    DRIVE tx=0 rx=1 order=lsb mask=CTRL_MASK value=0x00 payload=TX1
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TCK oe=CTRL_MASK
    SAMPLE tx=0 rx=1 order=lsb delay=HALF-2
dr_lo_done:
    ; Shift DR bit 7 with TMS=1 -> Exit1-DR simultaneously (commits TDO byte to rx_result)
    DRIVE tx=0 rx=1 order=lsb mask=CTRL_MASK value=PIN_TMS payload=TX1
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TMS|PIN_TCK oe=CTRL_MASK
    SAMPLE tx=0 rx=1 order=lsb delay=HALF-2
    ; TMS=1 -> Update-DR
    SET mask=CTRL_MASK value=PIN_TMS oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TMS|PIN_TCK oe=CTRL_MASK
    WAIT cycles=HALF-2
    ; TMS=0 -> Run-Test/Idle
    SET mask=CTRL_MASK value=0x00 oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=CTRL_MASK value=PIN_TCK oe=CTRL_MASK
    WAIT cycles=HALF-2
    ; Park TCK=0, TMS=0, then release all JTAG outputs cleanly
    SET mask=CTRL_MASK value=0x00 oe=CTRL_MASK
    WAIT cycles=HALF-2
    SET mask=0x0f value=0x00 oe=0x00
    HALT
