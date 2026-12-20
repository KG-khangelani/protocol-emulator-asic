# SPDX-License-Identifier: Apache-2.0
# E0096. All coordinates in micrometres on the frozen floorplan.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
set_propagated_clock [all_clocks]
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set e96_sequence 0

proc e96_pick {cell leaf} {
    set matches {}
    foreach pin [get_pins -of_objects [get_cells $cell]] {
        if {[get_full_name $pin] eq "$cell/$leaf"} {lappend matches $pin}
    }
    if {[llength $matches] != 1} {error "Ambiguous pin $cell/$leaf"}
    return [lindex $matches 0]
}

proc e96_isolate {sinks x y size} {
    global e96_sequence
    set names {}
    set nets {}
    foreach sink $sinks {
        if {[get_property $sink direction] ne "input"} {error "Not a load"}
        lappend names [get_full_name $sink]
        lappend nets [get_full_name [get_nets -of_objects $sink]]
    }
    if {[llength [lsort -unique $nets]] != 1} {error "Expected a single net"}
    insert_buffer -buffer_cell sg13cmos5l_buf_$size -load_pins $sinks \
        -location [list $x $y] -buffer_name relief_$e96_sequence -net_name relieved_$e96_sequence
    puts "RELIEF $e96_sequence $x $y $size $names"
    incr e96_sequence
}

proc e96_split {driver cell leaf x y} {
    set source [e96_pick $driver X]
    set net [get_nets -of_objects $source]
    set branch [e96_pick $cell $leaf]
    if {[get_full_name [get_nets -of_objects $branch]] ne [get_full_name $net] ||
        [llength [get_pins -of_objects $net]] != 9} {error "Unexpected eight-load branch"}
    e96_isolate [list $branch] $x $y 4
}

proc e96_read_net {bit x} {
    set src [e96_pick store.program_memory [format {A_DOUT[%d]} $bit]]
    set sinks {}
    foreach pin [get_pins -of_objects [get_nets -of_objects $src]] {
        if {[get_property $pin direction] eq "input"} {lappend sinks $pin}
    }
    e96_isolate $sinks $x 436.05 8
}

# PLAN
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl
estimate_parasitics -global_routing
write_views
