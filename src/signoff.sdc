# Final timing is judged at the real 60 MHz clock. Placement and routing aim at 15 ns to leave room.
set ::env(CLOCK_PERIOD) 16.666
source $::env(SCRIPTS_DIR)/base.sdc
