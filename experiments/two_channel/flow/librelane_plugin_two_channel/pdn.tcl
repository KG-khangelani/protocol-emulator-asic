# SPDX-License-Identifier: Apache-2.0
# Regular supply straps, and straps in line with the supply columns of every SRAM.
# The SRAMs and their places are read from the design.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/set_global_connections.tcl
set_global_connections
set_voltage_domain -name CORE -power $::env(VDD_NET) -ground $::env(GND_NET)
set block [ord::get_db_block]
if {[$block getDbUnitsPerMicron] != 1000} {error "Expected 1000 units per micron"}
set core [$block getCoreArea]
if {[$core xMin] != 2880} {error "Unexpected core origin"}

# Column centres inside the macro, from sram-preparation.json. connect.py checks each one.
set columns(VPWR) {
    5.665 16.905 28.145 39.385 50.625 61.865 73.105 84.345 95.585 106.825 118.065 129.305 140.545 151.785
    163.025 174.265 195.445 205.745 210.895 221.195 242.375 253.615 264.855 276.095 287.335 298.575 309.815
    321.055 332.295 343.535 354.775 366.015 377.255 388.495 399.735 410.975
}
set columns(VGND) {
    11.285 22.525 33.765 45.005 56.245 67.485 78.725 89.965 101.205 112.445 123.685 134.925 146.165 157.405
    168.645 179.885 190.295 200.595 216.045 226.345 236.755 247.995 259.235 270.475 281.715 292.955 304.195
    315.435 326.675 337.915 349.155 360.395 371.635 382.875 394.115 405.355
}
set first(VPWR) 12880
set first(VGND) 16980
set pitch 50000

set macros {}
foreach inst [$block getInsts] {
    if {![$inst isBlock]} {continue}
    if {[[$inst getMaster] getName] ne "RM_IHPSG13_1P_256x32_c2_bm_bist"} {error "Unknown macro [$inst getName]"}
    if {![$inst isFixed] || [lsearch {MX FS} [$inst getOrient]] < 0} {error "Unexpected place of [$inst getName]"}
    set box [$inst getBBox]
    lappend macros [list [$box xMin] [$box xMax] [$inst getName]]
}
if {![llength $macros]} {error "No SRAM in the design"}
set macros [lsort -integer -index 0 $macros]

set straps {}
foreach net {VPWR VGND} {
    for {set x $first($net)} {$x + 1050 <= [$core xMax]} {incr x $pitch} {
        set free 1
        foreach m $macros {if {$x + 1050 > [lindex $m 0] && $x - 1050 < [lindex $m 1]} {set free 0}}
        if {$free} {lappend straps [list $x $net]}
    }
    foreach m $macros {
        foreach c $columns($net) {lappend straps [list [expr {[lindex $m 0] + round($c * 1000)}] $net]}
    }
}
set straps [lsort -integer -index 0 $straps]
foreach a $straps b [lrange $straps 1 end] {
    if {$b ne "" && [lindex $b 0] - [lindex $a 0] < 4100} {error "Straps too close: $a and $b"}
}

define_pdn_grid -name stdcell_grid -starts_with POWER -voltage_domains CORE -pins Metal4
foreach s $straps {
    lassign $s x net
    add_pdn_stripe -grid stdcell_grid -layer Metal4 -width 2.1 -pitch 2000 \
        -offset [expr {($x - 2880) / 1000.0}] -number_of_straps 1 -nets $net
}
add_pdn_stripe -grid stdcell_grid -layer $::env(PDN_RAIL_LAYER) -width $::env(PDN_RAIL_WIDTH) -followpins
add_pdn_connect -grid stdcell_grid -layers "$::env(PDN_RAIL_LAYER) Metal4"
set k 0
foreach m $macros {
    set grid sram_grid_$k
    define_pdn_grid -macro -name $grid -instances [list [lindex $m 2]] -grid_over_boundary -halo {0 0} -starts_with POWER
    foreach net {VPWR VGND} {
        foreach c $columns($net) {
            add_pdn_stripe -grid $grid -layer Metal4 -width 2.1 -pitch 2000 -offset $c -number_of_straps 1 \
                -nets $net -extend_to_boundary
        }
    }
    incr k
}
puts "PDN_PLAN [llength $macros] macros, [llength $straps] straps"
