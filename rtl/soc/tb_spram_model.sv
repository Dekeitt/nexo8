`timescale 1ns/1ps
// Simulation-only independent normal-mode model of the documented primitive.
// Not a vendor timing model. Unknown power-on memory forces reset initialization.
module SB_SPRAM256KA (
    input wire [13:0] ADDRESS,
    input wire [15:0] DATAIN,
    input wire [3:0] MASKWREN,
    input wire WREN, CHIPSELECT, CLOCK, STANDBY, SLEEP, POWEROFF,
    output logic [15:0] DATAOUT
);
    logic [15:0] mem [0:16383];
    integer n;
    always @(posedge CLOCK) begin
        if (!POWEROFF || STANDBY || SLEEP)
            $fatal(1,"SPRAM model only supports normal power mode");
        if (CHIPSELECT) begin
            if (WREN) begin
                for (n=0;n<4;n=n+1)
                    if (MASKWREN[n]) mem[ADDRESS][4*n+:4] <= DATAIN[4*n+:4];
                DATAOUT <= 16'hxxxx;
            end else DATAOUT <= mem[ADDRESS];
        end
    end
endmodule

// Functional simulation only. PORTB repeats the input clock and PORTA is twice as
// fast: the ratio between them is real, the absolute frequency is not.
module SB_PLL40_2F_PAD #(
    parameter FEEDBACK_PATH = "", PLLOUT_SELECT_PORTA = "", PLLOUT_SELECT_PORTB = "",
    parameter [3:0] DIVR = 0, parameter [6:0] DIVF = 0, parameter [2:0] DIVQ = 0, FILTER_RANGE = 0
)(
    input wire PACKAGEPIN, RESETB, BYPASS,
    output logic PLLOUTGLOBALA, output wire PLLOUTGLOBALB, output logic LOCK
);
    realtime last = 0, half = 5;
    initial begin PLLOUTGLOBALA = 0; LOCK = 0; repeat (8) @(posedge PACKAGEPIN); LOCK = 1; end
    assign PLLOUTGLOBALB = PACKAGEPIN;
    always @(PACKAGEPIN) begin
        half = $realtime - last; last = $realtime;
        PLLOUTGLOBALA = 1; #(half / 2) PLLOUTGLOBALA = 0;
    end
endmodule

// Output pin with a register (0101) or two edges (0100). No input.
module SB_IO #(parameter [5:0] PIN_TYPE = 0)(
    inout wire PACKAGE_PIN, input wire OUTPUT_CLK, D_OUT_0, D_OUT_1
);
    logic rise, fall;
    always @(posedge OUTPUT_CLK) rise <= D_OUT_0;
    always @(negedge OUTPUT_CLK) fall <= D_OUT_1;
    assign PACKAGE_PIN = PIN_TYPE[5:2] == 4'b0101 || OUTPUT_CLK ? rise : fall;
endmodule
