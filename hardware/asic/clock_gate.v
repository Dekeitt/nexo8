// The clock gates of SKY130, which its Liberty files describe in a way Yosys does not read:
// the enable is taken while the clock is low, so the pulse is whole or absent.
module sky130_fd_sc_hd__dlclkp_1(input CLK, GATE, output GCLK);
    reg open;
    always @* if (!CLK) open = GATE;
    assign GCLK = CLK & open;
endmodule
module sky130_fd_sc_hd__dlclkp_2(input CLK, GATE, output GCLK);
    reg open;
    always @* if (!CLK) open = GATE;
    assign GCLK = CLK & open;
endmodule
module sky130_fd_sc_hd__dlclkp_4(input CLK, GATE, output GCLK);
    reg open;
    always @* if (!CLK) open = GATE;
    assign GCLK = CLK & open;
endmodule
