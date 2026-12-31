# Cell timing at the three corners of the process. run.py sets lib.
define_corners slow typical fast
read_liberty -corner slow $lib/lib/sky130_fd_sc_hd__ss_100C_1v60.lib
read_liberty -corner typical $lib/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
read_liberty -corner fast $lib/lib/sky130_fd_sc_hd__ff_n40C_1v95.lib
if {$chip} { foreach corner {slow typical fast} { read_liberty -corner $corner $out/sram_$corner.lib } }
