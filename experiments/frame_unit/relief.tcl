# SPDX-License-Identifier: Apache-2.0
# Give the SRAM strong local buffers, then split long nets at the fanout limit.
# Everything is found by connectivity, so a new netlist needs no edits.
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
set_propagated_clock [all_clocks]
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set block [ord::get_db_block]
set count 0

proc sta_pin {iterm} {
    set cell [[$iterm getInst] getName]
    set name "$cell/[[$iterm getMTerm] getName]"
    foreach pin [get_pins -of_objects [get_cells [list $cell]]] {
        if {[get_full_name $pin] eq $name} {return $pin}
    }
    error "No pin $name"
}
proc centre {iterm} {
    set b [$iterm getBBox]
    return [list [expr {([$b xMin] + [$b xMax]) / 2000.0}] [expr {([$b yMin] + [$b yMax]) / 2000.0}]]
}
proc relieve {iterms x y size} {
    global count
    set pins {}
    foreach i $iterms {lappend pins [sta_pin $i]}
    insert_buffer -buffer_cell sg13cmos5l_buf_$size -load_pins $pins -location [list $x $y] \
        -buffer_name relief_$count -net_name relieved_$count
    puts "RELIEF $count $size [llength $pins] [[lindex $iterms 0] getName]"
    incr count
}
proc loads {net} {
    set out {}
    foreach i [$net getITerms] {if {[$i isInputSignal]} {lappend out $i}}
    return $out
}

if {[$block getDbUnitsPerMicron] != 1000} {error "Expected 1000 units per micron"}
set macro [$block findInst "store.program_memory"]
set inputs [dict create]
foreach i [$macro getITerms] {
    set net [$i getNet]
    set leaf [[$i getMTerm] getName]
    if {$net eq "NULL" || [$net getSigType] ne "SIGNAL"} {continue}
    if {[$i isOutputSignal]} {
        set sinks [loads $net]
        if {[llength $sinks]} {relieve $sinks [lindex [centre $i] 0] 436.05 8}
    } elseif {[$i isInputSignal] && ![string match "A_CLK" $leaf] && ![string match "A_BIST*" $leaf] &&
              ![string match "sram_buffered*" [$net getName]]} {
        dict lappend inputs [$net getName] $i
    }
}
dict for {name pins} $inputs {
    if {[string match "*L_HI*" $name] || [string match "*L_LO*" $name]} {continue}
    # At most four mask pins per buffer, placed at their middle.
    for {set k 0} {$k < [llength $pins]} {incr k 4} {
        set part [lrange $pins $k [expr {$k + 3}]]
        set x 0
        foreach i $part {set x [expr {$x + [lindex [centre $i] 0]}]}
        relieve $part [expr {$x / [llength $part]}] 436.05 4
    }
}

# A smallest-size gate is too weak for a long wire. Buffer it next to its output.
foreach net [$block getNets] {
    if {[$net getSigType] ne "SIGNAL"} {continue}
    set drv [$net getFirstOutput]
    set sinks [loads $net]
    if {$drv eq "NULL" || ![llength $sinks]} {continue}
    set b [$net getTermBBox]
    set span [expr {([$b xMax] - [$b xMin] + [$b yMax] - [$b yMin]) / 1000.0}]
    set cell [[[$drv getInst] getMaster] getName]
    if {![string match "*_1" $cell]} {continue}
    # Gates with stacked transistors are about half as strong.
    set stacked [regexp {_(x?nor|a[0-9]+oi|o[0-9]+ai|nand[34])[0-9]*b?_1$} $cell]
    if {$span < ($stacked ? 150 : 300)} {continue}
    relieve $sinks {*}[centre $drv] 4
}

# Antenna repair may still add diodes, so a long net keeps at most half the limit.
# The second pass splits what the first one left with five loads.
foreach pass {1 2} {
    foreach net [$block getNets] {
        if {[$net getSigType] ne "SIGNAL"} {continue}
        set sinks [loads $net]
        set drv [$net getFirstOutput]
        if {[llength $sinks] < 5 || $drv eq "NULL"} {continue}
        set b [$net getTermBBox]
        set span [expr {([$b xMax] - [$b xMin] + [$b yMax] - [$b yMin]) / 1000.0}]
        if {$span < 300} {continue}
        lassign [centre $drv] dx dy
        set far {}
        foreach i $sinks {
            lassign [centre $i] x y
            lappend far [list [expr {abs($x - $dx) + abs($y - $dy)}] $i $x $y]
        }
        set half [expr {[llength $far] / 2}]
        set far [lrange [lsort -real -decreasing -index 0 $far] 0 [expr {$half - 1}]]
        set x 0; set y 0; set part {}
        foreach f $far {
            lappend part [lindex $f 1]
            set x [expr {$x + [lindex $f 2] / $half}]; set y [expr {$y + [lindex $f 3] / $half}]
        }
        relieve $part $x $y 4
    }
}
puts "RELIEF_TOTAL $count"
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl
estimate_parasitics -global_routing
write_views
