# D106. Set the last-tick stationary release deadline to 22

20 December 2026 · [G31](../specs/spi-deadline.md) · [E0103](../../evidence/E0103-spi-deadline/README.md)

For K = 29, reject requests for release by 21 stationary synchronized
samples. All nine v1 classes were available in the exclusion. The
128-word five-class witness meets 22, releases by four synchronized CS-high
samples and halts by 36 stationary selected samples. Adding the two input
stages gives public bounds of 24, 6 and 38 clocks, respectively.

The [exclusion](../../experiments/spi_deadline/exclude.py) relies on
release after four high CS samples even if SCK continues to change.
The stationary rule also applies to malformed selected clocks.
For adjacent internal reply bits that cannot be started from the ends
of either payload, forcing the late input sample, clock tests, CS
checks and next output update leaves two histories in the same state
one tick apart with incompatible duties.

Only stationary release is proved minimal. A peer that parks SCK
immediately upon abort or relaxes another output deadline needs its
own analysis. A 115-word alternative remains useful when release by
33 synchronized stationary samples is acceptable.
