`timescale 1ns/1ps
// Models of the two cells that rtl/chip/memory.sv takes from the process.

// Passes the clock pulses that follow a cycle with `en`.
module nexo8_clock_gate(input wire clk, en, output wire gated);
    reg open = 1'b0;
    always_latch if (!clk) open = en;
    assign gated = clk && open;
endmodule

// SRAM of 1024 x 64 bits, one port, with the pins of an OpenRAM block. The answer to a read
// is unknown until the clock falls, and so it is after a write.
module nexo8_sram(
    input wire clk0, csb0, web0,
    input wire [7:0] wmask0,
    input wire [9:0] addr0,
    input wire [63:0] din0,
    output reg [63:0] dout0
);
    reg [63:0] mem [0:1023];
    reg [9:0] at;
    reg reading = 1'b0, started = 1'b0;    // until reset, the inputs may be unknown
    always @(posedge clk0) begin
        dout0 <= 64'hx; reading <= !csb0 && web0; at <= addr0;
        if (^{csb0, web0} !== 1'bx) started <= 1'b1;
        else if (started) $fatal(1, "%m: unknown control");
        if (!csb0 && ^addr0 === 1'bx) $fatal(1, "%m: unknown address");
        if (!csb0 && !web0) for (int i = 0; i < 8; i = i + 1)
            if (wmask0[i] !== 1'b0) mem[addr0][8*i +: 8] <= wmask0[i] ? din0[8*i +: 8] : 8'hx;
    end
    always @(negedge clk0) if (reading) dout0 <= mem[at];
endmodule
