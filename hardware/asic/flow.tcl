# From a SKY130 netlist to a routed block. run.py sets top, density, spread, lib, pdk, out and unused.
read_lef $lib/techlef/sky130_fd_sc_hd__nom.tlef
read_lef $lib/lef/sky130_fd_sc_hd.lef
if {$chip} { read_lef $out/sram.lef }
read_verilog $out/netlist.v
link_design $top
foreach cell $unused { catch {set_dont_use $cell} }
source $here/constraints.tcl
### FLOORPLAN: run.py sets the die and its tracks here; those Tcl commands do not work inside Python.
tapcell -distance 13 -tapcell_master sky130_fd_sc_hd__tapvpwrvgnd_1 -endcap_master sky130_fd_sc_hd__decap_3 -halo_width_x 4 -halo_width_y 4
foreach {net kind pins} {VPWR -power {VPWR VPB} VGND -ground {VGND VNB}} {
    foreach pin $pins { add_global_connection -net $net -pin_pattern ^$pin$ $kind }
}
global_connect
set_voltage_domain -power VPWR -ground VGND
define_pdn_grid -name grid -pins met5
add_pdn_stripe -grid grid -layer met1 -width 0.48 -followpins
add_pdn_stripe -grid grid -layer met4 -width 1.6 -pitch 50 -offset 12
add_pdn_stripe -grid grid -layer met5 -width 1.6 -pitch 50 -offset 12
add_pdn_connect -grid grid -layers {met1 met4}
add_pdn_connect -grid grid -layers {met4 met5}
if {$chip} {
    # The upper straps cross the SRAM blocks and feed their supply rings.
    define_pdn_grid -macro -name sram -cells nexo8_sram -halo 4
    add_pdn_connect -grid sram -layers {met4 met5}
}
pdngen

if {$chip} { write_db $out/floorplan.odb }
if {$chip} {
    # Long wires go high up, over the SRAM blocks too, and leave the lower layers to the cells.
    set_routing_layers -signal met1-met5 -clock met3-met4
    foreach {layers kept} {met1-met2 0.1 met3-met5 0.05} { set_global_routing_layer_adjustment $layers $kept }
    # Per micron, as extracted from a first layout: twice what the technology file gives.
    foreach {layer kiloohms picofarads} {met1 1.78e-3 1.70e-4 met2 1.56e-3 1.57e-4 met3 1.84e-4 2.23e-4 met4 2.08e-4 1.91e-4 met5 5.8e-5 2.43e-4} {
        set_layer_rc -layer $layer -resistance $kiloohms -capacitance $picofarads
    }
} else {
    set_routing_layers -signal met1-met4 -clock met3-met4
}
set_wire_rc -signal -layer met2
set_wire_rc -clock -layer met3
# The logic of the whole chip is in the upper right corner.
place_pins -hor_layers met3 -ver_layers met2 {*}[expr {$chip ? {-exclude left:* -exclude bottom:* -exclude right:0-1250 -exclude top:0-900} : {}}]
global_placement -density $spread -pad_left 1 -pad_right 1 -timing_driven
estimate_parasitics -placement
repair_design -slew_margin 30 -cap_margin 30
repair_timing -setup
detailed_placement

repair_clock_inverters
set buffers [expr {$chip ? {sky130_fd_sc_hd__clkbuf_8 sky130_fd_sc_hd__clkbuf_16} : {sky130_fd_sc_hd__clkbuf_4 sky130_fd_sc_hd__clkbuf_8}}]
clock_tree_synthesis -buf_list $buffers -root_buf [lindex $buffers 0]
# It gives every gated clock a tree of three buffers or more. The gate itself can drive its few registers.
foreach gate [get_cells -quiet clock_gate_*] {
    set name [get_property $gate full_name]
    if {[string match clock_gate_all* $name]} continue
    set buffers {}
    set work [get_pins $name/GCLK]
    while {[llength $work]} {
        foreach cell [get_cells -of_objects [get_nets -of_objects [lindex $work 0]]] {
            set cell [get_property $cell full_name]
            if {[string match clkbuf_* $cell] && $cell ni $buffers} { lappend buffers $cell; lappend work [get_pins $cell/X] }
        }
        set work [lrange $work 1 end]
    }
    if {[llength $buffers]} { remove_buffers {*}$buffers }
}
set_propagated_clock [all_clocks]
estimate_parasitics -placement
repair_clock_nets
estimate_parasitics -placement
repair_timing -setup -setup_margin 0.1
repair_timing -hold -hold_margin 0.05
detailed_placement
check_placement -verbose
write_db $out/placed.odb

### ROUTING: run.py can start again from here.
if {$chip} {
    # Each clock net asks for twice the space around it. There are a thousand, one for every gate, and they do not fit.
    foreach net [[ord::get_db_block] getNets] { if {[$net getNonDefaultRule] != {NULL}} { $net setNonDefaultRule NULL } }
    # A gate with distant registers needs all the strength there is.
    foreach gate [get_cells clock_gate_*] {
        set gate [get_property $gate full_name]
        set box [[[[[ord::get_db_block] findInst $gate] findITerm GCLK] getNet] getTermBBox]
        if {[$box xMax] - [$box xMin] + [$box yMax] - [$box yMin] > 300000} { replace_cell $gate sky130_fd_sc_hd__dlclkp_4 }
    }
}
global_route -congestion_iterations 50
if {$chip} {
    # The wires are longer than the placement foresaw. Repair again, now with their real paths.
    set shape {repair_design -slew_margin 30 -cap_margin 30}
    set early {repair_timing -hold -hold_margin 0.25}
    foreach repair [list $shape {repair_timing -setup -setup_margin 0.1} $early $shape $early] {
        estimate_parasitics -global_routing
        {*}$repair
        global_route -start_incremental -allow_congestion
        detailed_placement
        global_route -end_incremental -congestion_iterations 50
    }
    check_placement -verbose
    write_db $out/guided.odb
}
# On the whole chip this repair fails before the detailed routes exist, so it waits for them.
if {!$chip} { repair_antennas sky130_fd_sc_hd__diode_2 }
global_connect
detailed_route -output_drc $out/route.drc -droute_end_iter 40 -verbose 1
for {set turn 1} {$chip && $turn <= 3 && [check_antennas]} {incr turn} {
    write_db $out/wired.odb
    repair_antennas sky130_fd_sc_hd__diode_2
    global_connect
    detailed_route -output_drc $out/route.drc -droute_end_iter 40 -verbose 1
}
puts "RESULT antennas [check_antennas]"
filler_placement {sky130_fd_sc_hd__decap_8 sky130_fd_sc_hd__decap_6 sky130_fd_sc_hd__decap_4 sky130_fd_sc_hd__decap_3 sky130_fd_sc_hd__fill_2 sky130_fd_sc_hd__fill_1}
global_connect
write_db $out/routed.odb
write_def $out/$top.def
write_verilog $out/routed.v

define_process_corner -ext_model_index 0 nominal
extract_parasitics -ext_model_file $pdk/libs.tech/openlane/rules.openrcx.sky130A.nom.calibre
write_spef $out/$top.spef
puts "RESULT drc [detailed_route_num_drvs]"
