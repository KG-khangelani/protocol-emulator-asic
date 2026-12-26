# SPDX-License-Identifier: Apache-2.0
# Give every SRAM strong local buffers, then split long nets at the fanout limit.
# Everything is found by connectivity, so a new netlist needs no edits.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
set_propagated_clock [all_clocks]
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set block [ord::get_db_block]
source [file join [file dirname [file normalize [info script]]] sram.tcl]
set count 0

proc relieve {iterms x y size} {
    global count
    set pins {}
    foreach i $iterms {lappend pins [sta_pin $i]}
    insert_buffer -buffer_cell sg13cmos5l_buf_$size -load_pins $pins -location [list $x $y] \
        -buffer_name relief_$count -net_name relieved_$count
    puts "RELIEF $count $size [llength $pins] [[lindex $iterms 0] getName]"
    incr count
}
# All loads of a net with a port move to the buffer. The port keeps its net, so its name stays.
proc relieve_port {net x y size} {
    global count
    set name [$net getName]
    insert_buffer -net [get_nets [list $name]] -buffer_cell sg13cmos5l_buf_$size -location [list $x $y] \
        -buffer_name relief_$count -net_name relieved_$count
    puts "RELIEF_PORT $count $size $name"
    incr count
}
proc loads {net} {
    set out {}
    foreach i [$net getITerms] {if {[$i isInputSignal]} {lappend out $i}}
    return $out
}

foreach m [srams] {
    lassign $m macro sram top left
    set y [expr {$top + $MARGIN}]
    set inputs [dict create]
    foreach i [$macro getITerms] {
        set net [$i getNet]
        set leaf [[$i getMTerm] getName]
        if {$net eq "NULL" || [$net getSigType] ne "SIGNAL"} {continue}
        if {[$i isOutputSignal]} {
            set sinks [loads $net]
            if {[llength $sinks]} {relieve $sinks [lindex [centre $i] 0] $y 8}
        } elseif {[$i isInputSignal] && ![string match "A_CLK" $leaf] && ![string match "A_BIST*" $leaf] &&
                  ![string match "sram_buffered*" [$net getName]]} {
            dict lappend inputs [$net getName] $i
        }
    }
    dict for {name pins} $inputs {
        # Constant pins need no buffer.
        set drv [[$block findNet $name] getFirstOutput]
        if {$drv ne "NULL" && [string match "*_tie*" [[[$drv getInst] getMaster] getName]]} {continue}
        # At most four mask pins per buffer, placed at their middle.
        for {set k 0} {$k < [llength $pins]} {incr k 4} {
            set part [lrange $pins $k [expr {$k + 3}]]
            set x 0
            foreach i $part {set x [expr {$x + [lindex [centre $i] 0]}]}
            relieve $part [expr {$x / [llength $part]}] $y 4
        }
    }
    puts "RELIEF_SRAM $sram $count"
}

# A smallest-size gate is too weak for a long wire. Buffer it next to its output.
# This includes the wires to the output pads, which are up to 1 mm long and may have no other load.
foreach net [$block getNets] {
    if {[$net getSigType] ne "SIGNAL"} {continue}
    set drv [$net getFirstOutput]
    set sinks [loads $net]
    set ports [$net getBTerms]
    if {$drv eq "NULL" || !([llength $sinks] + [llength $ports])} {continue}
    set b [$net getTermBBox]
    set span [expr {([$b xMax] - [$b xMin] + [$b yMax] - [$b yMin]) / 1000.0}]
    set cell [[[$drv getInst] getMaster] getName]
    if {![string match "*_1" $cell]} {continue}
    # Gates with stacked transistors are about half as strong.
    set stacked [regexp {_(x?nor|a[0-9]+oi|o[0-9]+ai|nand[34])[0-9]*b?_1$} $cell]
    if {$span < ($stacked ? 150 : 300)} {continue}
    if {[llength $ports]} {relieve_port $net {*}[centre $drv] 4} else {relieve $sinks {*}[centre $drv] 4}
}

# {distance from the driver, pin, x, y} of every load, farthest first
proc by_distance {drv sinks} {
    lassign [centre $drv] dx dy
    set out {}
    foreach i $sinks {
        lassign [centre $i] x y
        lappend out [list [expr {abs($x - $dx) + abs($y - $dy)}] $i $x $y]
    }
    return [lsort -real -decreasing -index 0 $out]
}
proc relieve_group {group} {
    set n [llength $group]
    set x 0; set y 0; set part {}
    foreach f $group {
        lappend part [lindex $f 1]
        set x [expr {$x + [lindex $f 2] / $n}]; set y [expr {$y + [lindex $f 3] / $n}]
    }
    relieve $part $x $y 4
}

# Antenna repair may still add diodes, so a long net keeps at most half the limit.
# The second pass splits what the first one left with five loads. The third gives loads
# that share a far place one buffer there: a small gate at the end of a long wire can need
# three diodes, and four such gates on one net would break the fanout limit.
foreach pass {split split far} {
    foreach net [$block getNets] {
        if {[$net getSigType] ne "SIGNAL"} {continue}
        set sinks [loads $net]
        set drv [$net getFirstOutput]
        if {$drv eq "NULL" || [llength $sinks] < ($pass eq "far" ? 2 : 5)} {continue}
        set b [$net getTermBBox]
        set span [expr {([$b xMax] - [$b xMin] + [$b yMax] - [$b yMin]) / 1000.0}]
        if {$span < 300} {continue}
        set far [by_distance $drv $sinks]
        if {$pass eq "far"} {
            set group {}
            foreach f $far {if {[lindex $f 0] > 300} {lappend group $f}}
            if {[llength $group] < 2} {continue}
        } else {
            set group [lrange $far 0 [expr {[llength $far] / 2 - 1}]]
        }
        relieve_group $group
    }
    puts "RELIEF_PASS $pass $count"
}
puts "RELIEF_TOTAL $count"
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl
estimate_parasitics -global_routing
write_views
