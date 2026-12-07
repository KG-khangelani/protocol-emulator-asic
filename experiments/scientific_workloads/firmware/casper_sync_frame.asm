; SPDX-License-Identifier: Apache-2.0
; G10 Workload B (Offline Scientific Sensor-Log / CASPER-Style Sync Adapter):
; Bounded Single-Epoch Sync-Strobe, 16-Bit Frame-ID Header & Sample-Gate Generator
;
; Target: frozen v1.0.0 od128-sram-v1 (runtime interface 0x22, zero RTL edits)
; R1 Classification: REPRESENTABLE_WITH_HOST_ADAPTER
; Provenance Tier: MODEL_SIMULATION (paired with OFFLINE_SYNTHETIC_FIXTURE host adapter)
;
; Pin map (uio[7:0]):
;   uio[0] (out) = SYNC_STROBE    (8-clk deterministic integration epoch boundary strobe)
;   uio[1] (out) = FRAME_VALID    (active-HIGH framing envelope across TX0 + TX1 header)
;   uio[2] (out) = SAMPLE_GATE    (4x sub-integration enable gates: 4 HIGH / 16 LOW = 20-clk cadence)
;   uio[3] (out) = EPOCH_STATUS   (1x 4-clk = EPOCH_DONE; 1x 10-clk = ARM_SYNC_TIMEOUT)
;   uio[4] (out) = FRAME_TX       (16-bit MSB-first TX0|TX1 packet header via SHIFT_BURST, 6 clks/bit)
;   uio[5] (in)  = FRAME_RX_PAD   (kept Hi-Z input for SHIFT_BURST partner)
;   uio[6] (in)  = RESERVED_IN    (kept Hi-Z input)
;   uio[7] (in)  = ARM_SYNC_IN    (active-HIGH external PPS/epoch-arm gate)
.target od128-sram-v1
.const OUT_OE        0x1F
.const ALL_MASK      0xFF
.const BIT_SYNC      0x01
.const BIT_FVALID    0x02
.const BIT_SGATE     0x04
.const BIT_STATUS    0x08
.const MASK_END_FRM  0x12
.const ARM_TIMEOUT   32
.const FRAME_PERIOD  6
.data TX0 0x42
.data TX1 0xE7
.idle 0x00

entry:
    ; Arm uio[4:0] outputs LOW; keep uio[7:5] Hi-Z inputs
    SET mask=ALL_MASK value=0x00 oe=OUT_OE
    ; Bounded wait for external epoch arm signal (ARM_SYNC_IN on pin 7 HIGH)
    WAIT_PIN pin=7 level=1 timeout=ARM_TIMEOUT on_timeout=arm_timeout
    ; Emit exact 8-clock SYNC_STROBE marking integration epoch T0
    SET mask=BIT_SYNC value=BIT_SYNC oe=BIT_SYNC
    WAIT cycles=6
    SET mask=BIT_SYNC value=0x00 oe=BIT_SYNC
    WAIT cycles=2
    ; Emit 16-bit packet boundary header (TX0=epoch ID, TX1=sub-band mask) via alternating SHIFT_BURST
    SET mask=BIT_FVALID value=BIT_FVALID oe=BIT_FVALID
    SHIFT_BURST tx=4 rx=5 order=msb period=FRAME_PERIOD
    SHIFT_BURST tx=4 rx=5 order=msb period=FRAME_PERIOD
    SET mask=MASK_END_FRM value=0x00 oe=MASK_END_FRM
    WAIT cycles=2
    ; Emit 4 evenly spaced sub-integration SAMPLE_GATE pulses (4 clks HIGH / 16 clks LOW)
    LOOP count=4 end=gates_done
    SET mask=BIT_SGATE value=BIT_SGATE oe=BIT_SGATE
    WAIT cycles=2
    SET mask=BIT_SGATE value=0x00 oe=BIT_SGATE
    WAIT cycles=14
gates_done:
    ; Emit 4-clock EPOCH_DONE strobe and cleanly release all pins to Hi-Z
    SET mask=BIT_STATUS value=BIT_STATUS oe=BIT_STATUS
    WAIT cycles=2
    SET mask=ALL_MASK value=0x00 oe=0x00
    HALT

arm_timeout:
    ; ARM_SYNC_IN absent within bound: 1x 10-clock timeout alarm (zero sync/frame/gate pulses)
    SET mask=OUT_OE value=BIT_STATUS oe=OUT_OE
    WAIT cycles=8
    SET mask=ALL_MASK value=0x00 oe=0x00
    HALT
