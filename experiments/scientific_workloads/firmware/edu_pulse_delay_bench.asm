; SPDX-License-Identifier: Apache-2.0
; G10 Workload A (Educational Laboratory): Programmable Pulse-Delay &
; Logic-Analyzer Stimulus-Response Bench
;
; Target: frozen v1.0.0 od128-sram-v1 (runtime interface 0x22, zero RTL edits)
; R1 Classification: REPRESENTABLE_ON_V1
; Provenance Tier: MODEL_SIMULATION (50 MHz flow target; 20 ns/clock)
;
; Pin map (uio[7:0]):
;   uio[0] (out) = STIM_A        (12-clk primary stimulus pulse)
;   uio[1] (out) = STIM_B        (12-clk delayed pulse after 6-clk non-overlap dead-time)
;   uio[2] (out) = BENCH_CLK     (5.000 MHz 50%-duty synchronous probe clock: 5 LOW / 5 HIGH)
;   uio[3] (out) = BENCH_STATUS  (1x 6-clk = PASS; 2x 3-clk = TRIG_TIMEOUT; 3x 3-clk = ECHO_TIMEOUT)
;   uio[4] (out) = PROBE_TX      (8-bit MSB-first challenge byte from TX0 via DRIVE)
;   uio[5] (in)  = PROBE_RX      (8-bit MSB-first DUT reply captured via SAMPLE into RX)
;   uio[6] (in)  = DUT_ECHO_IN   (active-HIGH DUT echo/ready response within bounded window)
;   uio[7] (in)  = TRIG_IN       (active-HIGH lab bench trigger gate)
.target od128-sram-v1
.const OUT_OE        0x1F
.const ALL_MASK      0xFF
.const BIT_STIM_A    0x01
.const BIT_STIM_B    0x02
.const BIT_STIM_AB   0x03
.const BIT_CLK       0x04
.const BIT_STATUS    0x08
.const MASK_POST_PRB 0x1C
.const TRIG_TIMEOUT  30
.const ECHO_TIMEOUT  24
.const PULSE_WAIT    10
.const DEADTIME_WAIT 4
.const HALF_CLK_WAIT 3
.const SAMPLE_DELAY  3
.data TX0 0x5A
.data TX1 0x00
.idle 0x00

entry:
    ; Arm uio[4:0] outputs LOW; keep uio[7:5] Hi-Z inputs
    SET mask=ALL_MASK value=0x00 oe=OUT_OE
    ; Bounded wait for external lab trigger (TRIG_IN on pin 7 HIGH)
    WAIT_PIN pin=7 level=1 timeout=TRIG_TIMEOUT on_timeout=trig_timeout
    ; Channel A primary stimulus pulse: exactly 12 clocks HIGH (WAIT 10 + 2)
    SET mask=BIT_STIM_A value=BIT_STIM_A oe=BIT_STIM_A
    WAIT cycles=PULSE_WAIT
    ; Programmable non-overlap dead-time: both STIM_A and STIM_B LOW for exactly 6 clocks
    SET mask=BIT_STIM_AB value=0x00 oe=BIT_STIM_AB
    WAIT cycles=DEADTIME_WAIT
    ; Channel B delayed stimulus pulse: exactly 12 clocks HIGH
    SET mask=BIT_STIM_B value=BIT_STIM_B oe=BIT_STIM_B
    WAIT cycles=PULSE_WAIT
    SET mask=BIT_STIM_B value=0x00 oe=BIT_STIM_B
    ; Bounded wait for student DUT echo response (DUT_ECHO_IN on pin 6 HIGH)
    WAIT_PIN pin=6 level=1 timeout=ECHO_TIMEOUT on_timeout=echo_timeout
    ; 8-bit full-duplex challenge/response capture (50%-duty 5.000 MHz BENCH_CLK)
    LOOP count=8 end=probe_done
    DRIVE tx=4 rx=5 order=msb mask=BIT_CLK value=0x00 drive=push_pull payload=TX0
    WAIT cycles=HALF_CLK_WAIT
    SET mask=BIT_CLK value=BIT_CLK oe=BIT_CLK
    SAMPLE tx=4 rx=5 order=msb delay=SAMPLE_DELAY
probe_done:
    ; Clear BENCH_CLK and PROBE_TX; emit 1x 6-clock PASS pulse on BENCH_STATUS
    SET mask=MASK_POST_PRB value=BIT_STATUS oe=MASK_POST_PRB
    WAIT cycles=4
    ; Release all shared pins cleanly to Hi-Z and HALT
    SET mask=ALL_MASK value=0x00 oe=0x00
    HALT

trig_timeout:
    ; Trigger absent within bound: 2x 3-clock fault pulses on BENCH_STATUS
    SET mask=OUT_OE value=BIT_STATUS oe=OUT_OE
    WAIT cycles=1
    SET mask=BIT_STATUS value=0x00 oe=BIT_STATUS
    WAIT cycles=1
    SET mask=BIT_STATUS value=BIT_STATUS oe=BIT_STATUS
    WAIT cycles=1
    SET mask=ALL_MASK value=0x00 oe=0x00
    HALT

echo_timeout:
    ; DUT echo absent within bound: 3x 3-clock fault pulses on BENCH_STATUS
    LOOP count=3 end=echo_tmo_done
    SET mask=BIT_STATUS value=BIT_STATUS oe=BIT_STATUS
    WAIT cycles=1
    SET mask=BIT_STATUS value=0x00 oe=BIT_STATUS
    WAIT cycles=1
echo_tmo_done:
    SET mask=ALL_MASK value=0x00 oe=0x00
    HALT
