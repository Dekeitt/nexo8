# A fifth of the period is left outside for each input and each output.
create_clock -name clk -period $period [get_ports clk]
set data [all_inputs -no_clocks]
set_input_delay [expr 0.2 * $period] -clock clk $data
set_output_delay [expr 0.2 * $period] -clock clk [all_outputs]
set_driving_cell -lib_cell sky130_fd_sc_hd__buf_4 -pin X $data
set_driving_cell -lib_cell sky130_fd_sc_hd__clkbuf_16 -pin X [get_ports clk]
set_load 0.0334 [all_outputs]
set_clock_uncertainty 0.25 [get_clocks clk]
set_timing_derate -early 0.95
set_timing_derate -late 1.05
set_max_transition 1.5 [current_design]
set_max_fanout 16 [current_design]
group_path -name inside -from [all_registers -clock_pins] -to [concat [all_registers -data_pins] [get_pins -quiet */GATE]]
