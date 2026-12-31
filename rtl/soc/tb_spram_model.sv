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

// Functional simulation only: no insertion delay/skew model.
module SB_GB(input wire USER_SIGNAL_TO_GLOBAL_BUFFER, output wire GLOBAL_BUFFER_OUTPUT);
    assign GLOBAL_BUFFER_OUTPUT = USER_SIGNAL_TO_GLOBAL_BUFFER;
endmodule
