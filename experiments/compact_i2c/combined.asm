; SPDX-License-Identifier: Apache-2.0
; G56. TX0 is twice the ordinary address. TX1 is the write byte.
; UIO0 is SCL, UIO1 is SDA and UIO4..2 form the result marker.
.target rows255-b1
.idle 3
.data TX0 164
.data TX1 150

; Only the second visit to START initializes scratch to five.
; Both first address bits enter r6. On the way to the release this
; leaves scratch at 28 for the write and 33 for the read.
PORT oe=28 value=0
AT clocks=234 to=start
restart: LITERAL value=5
start: PIN out=1 mode=low
AT clocks=199
PIN out=0 mode=low
SEND out=1 bit=7 slot=0 od=1 to=r6

; SCL distinguishes 204 clocks of ordinary low time from STOP setup.
; Both waits branch directly to r0 on a hit, including on expiry.
low: AT clocks=204 pin=0 yes=release_a
PIN out=0 mode=release
UNTIL pin=0 level=1 clocks=49920 yes=r0
UNTIL pin=0 level=1 clocks=80 no=timeout

; At rj in the high-to-low dispatch, scratch has advanced j times.
; A hit clears scratch and selects the next operation. Misses on the
; subsequent partial traversal prepare the next scratch value.
r0: REPEAT count=31 yes=low
high: AT clocks=238
r1: REPEAT count=21 yes=ack_a
r2: REPEAT count=29 yes=ack_b
r3: REPEAT count=35 yes=restart
r4: REPEAT count=162 yes=rx6hi
r5: REPEAT count=35 yes=rx6lo
r6: REPEAT count=39 yes=release_d
r7: REPEAT count=10 yes=rx7
r8: REPEAT count=20 yes=ack_d

; The ordinary fall precedes r9. It is harmless during setup, when
; SCL is already low. r10 selects STOP after the controller NACK.
; r11 leaves SDA released for the second address ACK.
PIN out=0 mode=low
r9: REPEAT count=38 yes=a7
r10: REPEAT count=14 yes=prepare
r11: REPEAT count=16 yes=r8
r12: REPEAT count=40 yes=a6
r13: REPEAT count=39 yes=a5
r14: REPEAT count=39 yes=a4
r15: REPEAT count=39 yes=a3
r16: REPEAT count=39 yes=a2
r17: REPEAT count=39 yes=a1
r18: REPEAT count=39 yes=release_a
r19: REPEAT count=21 yes=d7
r20: REPEAT count=39 yes=d6
r21: REPEAT count=39 yes=d5
r22: REPEAT count=39 yes=d4
r23: REPEAT count=39 yes=d3
r24: REPEAT count=39 yes=d2
r25: REPEAT count=39 yes=d1
r26: REPEAT count=39 yes=release_d
r27: REPEAT count=61 yes=b7
r28: REPEAT count=39 yes=b6
r29: REPEAT count=39 yes=b5
r30: REPEAT count=39 yes=b4
r31: REPEAT count=39 yes=b3
r32: REPEAT count=39 yes=b2
r33: REPEAT count=39 yes=b1 no=ack_a

; These small waits also fill the low phase after r33. The three
; PIN actions check target ACK at the same edge as pulling SCL low.
ack_a: AT clocks=7 pin=0 no=ack_b
PIN out=0 mode=low pin=1 yes=prepare
SEND out=1 bit=7 slot=1 od=1 to=first_d
first_d: LITERAL value=230 to=r7
ack_b: AT clocks=6 pin=0 no=rx6lo
PIN out=0 mode=low pin=1 yes=prepare
LITERAL value=230 to=r6
ack_d: PIN out=0 mode=low pin=1 yes=prepare no=r3

; After a negative ACK, prepare runs one clock after the fall and
; still sees SCL high. After final NACK it runs at +3 and sees low.
; release_a and release_d serve both address/data ACKs and STOP.
prepare: PIN out=1 mode=low pin=0 yes=r2 no=r4
release_a: PIN out=1 mode=release pin=0 yes=good_hold no=r15
release_d: PIN out=1 mode=release pin=0 yes=bad_hold no=r23

; A label identifies the bit just sent. Send the next one now.
; A and B use TX0 on different address passes. D uses TX1.
a7: SEND out=1 bit=6 slot=0 od=1 to=r7
a6: SEND out=1 bit=5 slot=0 od=1 to=r9
a5: SEND out=1 bit=4 slot=0 od=1 to=r10
a4: SEND out=1 bit=3 slot=0 od=1 to=r11
a3: SEND out=1 bit=2 slot=0 od=1 to=r12
a2: SEND out=1 bit=1 slot=0 od=1 to=r13
a1: SEND out=1 bit=0 slot=0 od=1 to=r14
d7: SEND out=1 bit=6 slot=1 od=1 to=r16
d6: SEND out=1 bit=5 slot=1 od=1 to=r17
d5: SEND out=1 bit=4 slot=1 od=1 to=r18
d4: SEND out=1 bit=3 slot=1 od=1 to=r19
d3: SEND out=1 bit=2 slot=1 od=1 to=r20
d2: SEND out=1 bit=1 slot=1 od=1 to=r21
d1: SEND out=1 bit=0 slot=1 od=1 to=r22
b7: SEND out=1 bit=6 slot=0 od=1 to=r24
b6: SEND out=1 bit=5 slot=0 od=1 to=r25
b5: SEND out=1 bit=4 slot=0 od=1 to=r26
b4: SEND out=1 bit=3 slot=0 od=1 to=r27
b3: SEND out=1 bit=2 slot=0 od=1 to=r28
b2: SEND out=1 bit=1 slot=0 od=1 to=r29
b1: PIN out=1 mode=release to=r30

; Preserve the first captured bit through r4 or r5. Both comparisons
; clear scratch on a hit. Only the high-bit path restores bit seven.
rx7: TAKE rx=1 bit=7 commit=0
PIN out=0 mode=low to=r5
rx6hi: LITERAL value=128
rx6lo: AT clocks=2 pin=0 no=low
TAKE rx=1 bit=6 commit=0

; The six remaining lanes share each AT between low and high.
; The fall repeats until the synchronized SCL sample is low.
; Only TAKE on bit zero commits the assembled byte.
fall5: PIN out=0 mode=low pin=0 yes=fall5
t5: AT clocks=246 pin=0 yes=take5
PIN out=0 mode=release
UNTIL pin=0 level=1 clocks=49920 yes=t5
UNTIL pin=0 level=1 clocks=80 yes=t5 no=timeout
take5: TAKE rx=1 bit=5 commit=0
fall4: PIN out=0 mode=low pin=0 yes=fall4
t4: AT clocks=246 pin=0 yes=take4
PIN out=0 mode=release
UNTIL pin=0 level=1 clocks=49920 yes=t4
UNTIL pin=0 level=1 clocks=80 yes=t4 no=timeout
take4: TAKE rx=1 bit=4 commit=0
fall3: PIN out=0 mode=low pin=0 yes=fall3
t3: AT clocks=246 pin=0 yes=take3
PIN out=0 mode=release
UNTIL pin=0 level=1 clocks=49920 yes=t3
UNTIL pin=0 level=1 clocks=80 yes=t3 no=timeout
take3: TAKE rx=1 bit=3 commit=0
fall2: PIN out=0 mode=low pin=0 yes=fall2
t2: AT clocks=246 pin=0 yes=take2
PIN out=0 mode=release
UNTIL pin=0 level=1 clocks=49920 yes=t2
UNTIL pin=0 level=1 clocks=80 yes=t2 no=timeout
take2: TAKE rx=1 bit=2 commit=0
fall1: PIN out=0 mode=low pin=0 yes=fall1
t1: AT clocks=246 pin=0 yes=take1
PIN out=0 mode=release
UNTIL pin=0 level=1 clocks=49920 yes=t1
UNTIL pin=0 level=1 clocks=80 yes=t1 no=timeout
take1: TAKE rx=1 bit=1 commit=0
fall0: PIN out=0 mode=low pin=0 yes=fall0
t0: AT clocks=246 pin=0 yes=take0
PIN out=0 mode=release
UNTIL pin=0 level=1 clocks=49920 yes=t0
UNTIL pin=0 level=1 clocks=80 yes=t0 no=timeout
take0: TAKE rx=1 bit=0 commit=1

; RX is now public. Repurpose scratch for final NACK and STOP.
PIN out=0 mode=low
LITERAL value=231 to=r6
bad_hold: AT clocks=234
PORT oe=28 value=8 to=done
good_hold: AT clocks=234
PORT oe=28 value=4 to=done
timeout: PORT oe=28 value=12
done: HALT
