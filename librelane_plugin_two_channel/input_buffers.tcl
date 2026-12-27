# SPDX-License-Identifier: Apache-2.0
source $::env(SCRIPTS_DIR)/openroad/common/io.tcl
source $::env(SCRIPTS_DIR)/openroad/common/resizer.tcl
read_current_odb
set_propagated_clock [all_clocks]
source $::env(SCRIPTS_DIR)/openroad/common/set_rc.tcl
set block [ord::get_db_block]
source [file join [file dirname [file normalize [info script]]] sram.tcl]

# The nine slow inputs of the qualified design, with each pin's x inside an FS macro in um.
set expected {
    {A_ADDR[0]} 204.650
    {A_ADDR[1]} 204.140
    {A_ADDR[2]} 212.300
    {A_ADDR[3]} 211.280
    {A_ADDR[4]} 214.850
    {A_ADDR[5]} 213.830
    {A_ADDR[6]} 192.410
    A_WEN 205.670
    {A_DIN[15]} 172.020
}
set k 0
foreach m [srams] {
    lassign $m macro name top left
    set index 0
    foreach {leaf dx} $expected {
        set iterm [$macro findITerm $leaf]
        if {$iterm eq "NULL"} {error "Missing SRAM pin $name/$leaf"}
        set x [lindex [centre $iterm] 0]
        if {abs($x - $left / 1000.0 - $dx) > 0.0006} {error "SRAM pin $name/$leaf moved to $x"}
        insert_buffer -buffer_cell sg13cmos5l_buf_4 -load_pins [list [sta_pin $iterm]] \
            -location [list $x [expr {$top + $MARGIN}]] -buffer_name sram_input_buffer_m${k}_${index}_ \
            -net_name sram_buffered_input_m${k}_${index}_
        puts "INSERTED_SRAM_INPUT_BUFFER $k $index $name/$leaf"
        incr index
    }
    if {$index != 9} {error "Expected nine input buffers for each SRAM"}
    incr k
}
source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl
source $::env(SCRIPTS_DIR)/openroad/common/grt.tcl
estimate_parasitics -global_routing
write_views
