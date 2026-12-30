`timescale 1ns/1ps
// Synchronous 8 KiB byte ROM. The generated hex file has exactly 8192 lines.
module nexo8_rom #(
    parameter ROM_FILE = "build/boot.hex"
)(
    input logic clk, en,
    input logic [12:0] addr,
    output logic [7:0] q
);
    (* ram_style = "block" *) logic [7:0] mem [0:8191];
    initial $readmemh(ROM_FILE, mem);
    always_ff @(posedge clk)
        if (en) q <= mem[addr];
endmodule

// Logical 8 KiB SRAM, physically 4096 words of 16 bits with two byte enables.
// For iCE40 UP5K use one 32 KiB SPRAM macro; the remaining words are inaccessible.
// No assumed power-on contents: the bus controller explicitly clears every word.
module nexo8_ram #(
    parameter USE_SPRAM = 0
)(
    input logic clk, en,
    input logic [11:0] addr,
    input logic [1:0] we,
    input logic [15:0] d,
    output wire [15:0] q
);
    generate
        if (USE_SPRAM) begin : g_spram
            SB_SPRAM256KA ram (
                .ADDRESS({2'b00, addr}),
                .DATAIN(d),
                .MASKWREN({{2{we[1]}}, {2{we[0]}}}),
                .WREN(|we),
                .CHIPSELECT(en),
                .CLOCK(clk),
                .STANDBY(1'b0),
                .SLEEP(1'b0),
                .POWEROFF(1'b1),
                .DATAOUT(q)
            );
        end else begin : g_portable
            logic [15:0] mem [0:4095];
            logic [15:0] read_q;
            assign q = read_q;
            always_ff @(posedge clk) begin
                if (en) begin
                    if (|we) begin
                        if (we[0]) mem[addr][7:0] <= d[7:0];
                        if (we[1]) mem[addr][15:8] <= d[15:8];
                    end else read_q <= mem[addr];
                end
            end
        end
    endgenerate
endmodule
