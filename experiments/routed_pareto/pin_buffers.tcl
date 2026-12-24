# SPDX-License-Identifier: Apache-2.0
# E0092 only. Preserve the original nine audited SRAM input buffers in step 39.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
set_propagated_clock [all_clocks]
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl

# Fixed SRAM placement, FS orientation. Aim 15 um above the macro and legalize.
set expected {
    {A_DIN[23]}  343.460 input  1
    {A_DOUT[18]} 279.930 output 4
    {A_DOUT[20]} 302.410 output 4
    {A_DOUT[21]} 313.650 output 3
    {A_DOUT[22]} 324.890 output 4
    {A_DOUT[23]} 336.130 output 4
}
set macro [get_cells {store.program_memory}]
if {[llength $macro] != 1} {error "Expected one identified SRAM"}
set all_pins [get_pins -of_objects $macro]
set index 0
foreach {name x direction count} $expected {
    set pins {}
    foreach pin $all_pins {
        if {[get_full_name $pin] eq "store.program_memory/$name"} {
            lappend pins $pin
        }
    }
    if {[llength $pins] != 1 || [get_property [lindex $pins 0] direction] ne $direction} {
        error "Missing, ambiguous or unexpected SRAM pin $name"
    }
    set net [get_nets -of_objects $pins]
    if {[llength $net] != 1} {error "Expected one net for $name"}
    set loads {}
    foreach sink [get_pins -of_objects $net] {
        if {[get_property $sink direction] eq "input"} {lappend loads $sink}
    }
    if {[llength $loads] != $count} {error "Unexpected load count for $name"}
    set cell [expr {$direction eq "input" ? "sg13cmos5l_buf_4" : "sg13cmos5l_buf_8"}]
    insert_buffer -buffer_cell $cell -load_pins $loads \
        -location [list $x 436.050] -buffer_name resident_buf_$index \
        -net_name resident_buffered_$index
    puts "INSERTED_RESIDENT_BUFFER $index $name $cell $count"
    incr index
}
if {$index != 6} {error "Expected six new buffers"}
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl
estimate_parasitics -global_routing
write_views
