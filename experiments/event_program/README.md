# Programmable event sequences on od128-sram-v1

A fixture designer can assign pins, choose deadlines, change pulse widths and select different recovery actions by editing JSON. The host compiles the file once and loads the resulting image through the chip's existing byte-write and readback interface. During a run the chip itself samples the inputs and chooses the path. Neither example requires host polling or a rebuild of the chip.

| Example | Behavior if inputs arrive in time | Behavior on timeout |
| --- | --- | --- |
| [Detector fixture](detector.json) | A ready level permits a seven-clock exposure marker. A readout-done level then permits a two-clock latch marker. | Missing readiness leaves every output released. Missing readout completion emits an alarm. |
| [Redundant feed fixture](feed_fixture.json) | The primary valid signal gets the first window. The backup gets a window only after primary timeout. | Both absent emits a loss marker. A primary arriving after its window cannot steal a backup decision. |

To generate an image, run the following from the checkout root. Choose a fresh output directory.

```sh
python3 tools/event_program.py experiments/event_program/detector.json --out build/my-detector
```

The bundle contains the generated assembly, binary, listing, decoded instructions, load/readback plan and cost report. The cost is a conservative bound in **accepted execution edges from the first instruction through HALT**. Reset, loading and disabled cycles are outside that bound. A clock frequency is not needed to compile the file.

## Cost of changing roles

The generated detector image is 56 bytes. Its complete cold load and readback plan takes 126 rising clock edges. The feed image is 52 bytes and takes 118. These counts include reset, identification, bank selection, byte-by-byte verification, payload initialization and the two input synchronizer flush edges. They are separate from the subsequent 28-edge and 15-edge execution bounds. Host-side transfer overhead and pin settling can increase elapsed time.

Loading an image for every incoming event would spend more clocks on setup than either of these fixtures spends executing. A high-rate acquisition or feed adapter should keep its role resident. Continuous rearming without a fresh load is an open requirement for this profile format.

## Write a profile

A profile declares schema `event-program-v1`, named `inputs` and `outputs` mapped to distinct UIO pins 0â€“7, and a `body`. Each body executes its optional `pulses` in order, then its optional `await`. An empty body halts.

* Each pulse specifies `drive`, a map of output names to 0 or 1, and `ticks` from 1 through 65,537. Named pins drive their levels together for exactly that many accepted-edge intervals. The next instruction releases them. Consecutive pulses have a released interval between them. Unnamed pins remain released. External bias determines the physical level after release.
* An await specifies an input, a level, a timeout from 0 through 65,535, and two complete child bodies called `match` and `miss`. It observes the synchronized **level** on the instruction edge and at most `timeout` subsequent accepted edges. A match on the final edge wins. A timeout of zero samples once. A transient between input samples can be missed. Two loader flush edges establish default-low inputs before execution. An already asserted input can match immediately.
* Both branches may contain further waits and pulses. Each path ends at HALT with all outputs released. The compiler rejects overlapping pin assignments, unknown fields, unencodable values and images over 128 words. The longest accepted-edge bound includes the most expensive possible branch. The generated code contains no unbounded loop.

These are synthetic digital interface fixtures. The detector example represents handshake signals around an instrument. It does not implement detector readout, timestamping, calibration or a flight-qualified interface. The feed fixture accepts normalized valid signals from a separate adapter. It does not parse an exchange feed, route orders or measure market latency. Both examples are finite, single-shot programs. Continuous acquisition, buffering and a common timebase would require separate work.

For the independent cycle-by-cycle simulator checks, see [the evidence and replay command](../../evidence/E0070-event-program/README.md).
