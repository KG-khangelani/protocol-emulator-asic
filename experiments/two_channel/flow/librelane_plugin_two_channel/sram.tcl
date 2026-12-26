# SPDX-License-Identifier: Apache-2.0
# Shared by the buffering steps. Expects the resizer environment and $block.
set MARGIN 14.87 ;# um above the SRAM's pin edge, about four rows; detailed placement legalizes it
if {[$block getDbUnitsPerMicron] != 1000} {error "Expected 1000 units per micron"}

# {instance name top_in_um x_min} of every SRAM, left to right
proc srams {} {
    global block
    set out {}
    foreach i [$block getInsts] {
        if {[[$i getMaster] getName] ne "RM_IHPSG13_1P_256x32_c2_bm_bist"} {continue}
        if {[lsearch {MX FS} [$i getOrient]] < 0} {error "The signal pins of [$i getName] are not on its upper edge"}
        set b [$i getBBox]
        lappend out [list $i [$i getName] [expr {[$b yMax] / 1000.0}] [$b xMin]]
    }
    if {![llength $out]} {error "No SRAM in the design"}
    return [lsort -integer -index 3 $out]
}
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
