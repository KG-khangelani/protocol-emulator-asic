# E0135: What the chip's pads can drive, low-speed USB and 10BASE-T

26 December 2026 · [Script](run.py) · [Results](results/result.json) · [Decks and raw ngspice logs](results/)

- **USB:** 82 ohm in series with each line meets the low-speed limits at all three corners from 350 to
  600 pF. It does **not** meet them at 200 pF, where the edges are too fast. A light cable can give a
  device as little as 250 pF.
- **Ethernet:** one pad per wire puts 1.83 V across 100 ohm in the typical corner, 1.26 V in the slow
  one and 2.37 V in the fast one. 10BASE-T asks for a peak of 2.2 to 2.8 V.

Nothing here was measured. It is a circuit simulation of one pad cell with simple loads.

## The pad and the corners

The cell is `sg13cmos5l_IOPadInOut30mA`. Tiny Tapeout selects it for the shared pins
([pad list](https://github.com/TinyTapeout/tt-multiplexer/blob/7c96bba11fcc9f0926e276c397cb2293961ed35d/ol2/tt_top/tt_ihp_wrapper.v) with drive strength 2, [which picks this cell](https://github.com/TinyTapeout/tt-multiplexer/blob/7c96bba11fcc9f0926e276c397cb2293961ed35d/rtl/tt_ihp_gpio.v), at commit `7c96bba`).

| Corner | Transistors | Resistors | Temperature | Pad supply | Core supply |
|---|---|---|---:|---:|---:|
| Typical | `mos_tt` | `res_typ` | 25 °C | 3.3 V | 1.2 V |
| Slow | `mos_ss` | `res_wcs` | 125 °C | 3.0 V | 1.08 V |
| Fast | `mos_ff` | `res_bcs` | −40 °C | 3.6 V | 1.32 V |

## USB edges (`usb-edges-*`)

**Load:** one pad, the series resistor, then one capacitor to ground. Times are 10% to 90% of the pad
supply, at the capacitor. Limit: 75 to 300 ns (USB 2.0, T_LR and T_LF).

Each cell gives rise / fall in ns:

| Resistor | Corner | 200 pF | 350 pF | 600 pF |
|---|---|---:|---:|---:|
| none | typical | 24 / 22 | 42 / 39 | 72 / 66 |
| none | slow | 37 / 35 | 65 / 61 | 111 / 104 |
| none | fast | 17 / 16 | 29 / 27 | 50 / 47 |
| 68 ohm | typical | 47 / 44 | 83 / 78 | 142 / 133 |
| 68 ohm | slow | 59 / 55 | 103 / 97 | 177 / 166 |
| 68 ohm | fast | 42 / 39 | **73 / 69** | 125 / 118 |
| **82 ohm** | typical | **53 / 50** | 93 / 88 | 160 / 150 |
| **82 ohm** | slow | **64 / 61** | 113 / 106 | 193 / 182 |
| **82 ohm** | fast | **48 / 45** | 83 / 79 | 143 / 136 |

USB 2.0 section 7.1.2.1 sets the load. A device drives its own cable, 200 to 450 pF with the device
(section 7.1.1.2), plus the port at the other end. The text gives that port 150 pF, and figure 7-10 gives it 50 to
150 pF, so a device can see 250 to 600 pF. A host port with a socket must cover 200 to 600 pF.
82 ohm fits from 350 pF up. Below that the edges can be too fast. The times grow in a straight line
with the load, so the 75 ns limit is met from about 300 pF in the typical corner, 331 pF in the fast
one and 250 pF in the slow one. These three are calculated from the cases in the table, not simulated.

## USB levels and crossover (`usb-levels`, `usb-crossover-82ohm`)

**Load for the levels:** the spec's own, 1.5 kohm to 3.6 V for low and 15 kohm to ground for high,
both after the series resistor. Limits: low at most 0.3 V, high at least 2.8 V.

| Resistor | Low: typical / slow / fast | High: typical / slow / fast |
|---|---:|---:|
| 68 ohm | 0.218 / 0.256 / 0.199 V | 3.277 / 2.976 / 3.578 V |
| **82 ohm** | 0.247 / 0.285 / 0.229 V | 3.274 / 2.973 / 3.575 V |
| 100 ohm | 0.285 / **0.321** / 0.266 V | 3.271 / 2.969 / 3.570 V |
| 150 ohm | **0.383 / 0.418 / 0.366** V | 3.260 / 2.959 / 3.559 V |

So 82 ohm sits between two limits: 68 ohm is too fast in the fast corner, and 100 ohm breaks the low
level in the slow corner.

**Load for the crossover:** two pads, 82 ohm and 350 pF on each line, 1.5 kohm from D− to the pad supply,
and 15 kohm to ground on both lines. The lines cross at 1.62 and 1.71 V (typical), 1.49 and 1.59 V
(slow), 1.77 and 1.86 V (fast). Limits: 1.3 to 2.0 V.

## Ethernet (`ethernet-100ohm`)

**Load:** 100 ohm between the two wires and nothing else. One wire is driven high and the other low. This is a
static level, with no transformer, cable or signal shaping. Limit: 2.2 to 2.8 V peak
([PHY datasheet](https://ww1.microchip.com/downloads/en/devicedoc/8720a.pdf)).

| Pads per wire | Typical | Slow | Fast |
|---:|---:|---:|---:|
| **1** | **1.83 V** | 1.26 V | 2.37 V |
| 2 | 2.43 V | 1.87 V | 2.91 V |
| 3 | 2.69 V | 2.18 V | 3.12 V |

## Limits

- The loads are ideal. There is no cable model, bond wire, package, board trace or layout extraction.
- The diode models have only a typical corner.
- The foundry's circuit is taken as correct. No measurement of this pad on this process was found.

## Versions and command

- IHP-Open-PDK commit `e73adb4045731ddec21634146d536380057f6a26` (10 November 2026), directory
  `ihp-sg13cmos5l`. The pad netlist is `libs.ref/sg13cmos5l_io/spice/sg13cmos5l_io.spice`, SHA-256
  `1b07a9ee943fa0d9ed49c16f677f9b22d2098ac557e23477fe373ec279bafcf5`. `result.json` lists the hash of every model file.
- ngspice 42 (Ubuntu package `42+ds-3build1`).
- OpenVAF 23.5.0, from
  [openvaf-reloaded-osdi_0.3-31-gf47d557-linux_x64.tar.gz](https://fides.fe.uni-lj.si/openvaf/download/openvaf-reloaded-osdi_0.3-31-gf47d557-linux_x64.tar.gz),
  archive SHA-256 `9bc343d52e00529ddba452b90358cdd14da14ec7437d75dec2dbd621eda54bc8`.

About 2.5 minutes on four cores:

    git clone --filter=blob:none https://github.com/IHP-GmbH/IHP-Open-PDK
    git -C IHP-Open-PDK checkout e73adb4045731ddec21634146d536380057f6a26
    python3 run.py --pdk IHP-Open-PDK --openvaf ./openvaf --out results

The new `results` folder also gets a `.spiceinit`, kept here as `spiceinit.txt`, and links to the models.

## Earlier runs

The numbers were first computed on the morning of 26 December in two separate scripts, and `run.py` gave the
same values. One case differs: the first script used 1425 ohm to 3.6 V for the USB low level, so it printed
0.260 V typical and 0.299 V slow at 82 ohm. `run.py` uses the standard's 1.5 kohm.
