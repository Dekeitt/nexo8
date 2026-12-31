# Timing and power of the routed block with its extracted wires.
read_db $out/routed.odb
source $here/constraints.tcl
set_propagated_clock [all_clocks]
foreach corner {slow typical fast} { read_spef -corner $corner $out/$top.spef }
foreach net {VPWR VGND} { puts "RESULT supply $net [expr {[catch {check_power_grid -net $net} message] ? $message : "connected"}]" }
foreach corner {slow typical fast} {
    foreach group {inside clk} {
        foreach delay {max min} {
            set path [lindex [find_timing_paths -path_delay $delay -path_group $group -corner $corner] 0]
            if {$path != ""} { puts "RESULT slack $corner $group $delay [get_property $path slack]" }
        }
    }
}
report_checks -path_delay max -path_group inside -corner slow -format full
report_check_types -max_slew -max_capacitance -violators
report_design_area
if {$activity != ""} {
    # The benches run at 10 ns per cycle, whatever the period of the design. With another clock
    # here, the clock tree would be counted at one rate and the rest of the cells at another.
    create_clock -name clk -period 10 [get_ports clk]
    set_propagated_clock [all_clocks]
    read_vcd -scope $scope $activity
    report_activity_annotation
}
report_power -corner typical
