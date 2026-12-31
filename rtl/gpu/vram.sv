`timescale 1ns/1ps
// 32 KiB of video memory: 16384 words of 16 bits, one access per cycle, one write
// enable per 4-bit pixel. While `busy`, the block mover must wait; here it never is,
// but rtl/chip/memory.sv needs it. Contents and the output after a write are undefined.
module nexo8_vram #(parameter USE_SPRAM = 0)(
    input logic clk, en,
    input logic [13:0] addr,
    input logic [3:0] we,
    input logic [15:0] d,
    output wire [15:0] q,
    output wire busy
);
    assign busy = 1'b0;
    generate
        if (USE_SPRAM) begin : g_spram
            SB_SPRAM256KA ram (.ADDRESS(addr), .DATAIN(d), .MASKWREN(we), .WREN(|we),
                .CHIPSELECT(en), .CLOCK(clk), .STANDBY(1'b0), .SLEEP(1'b0),
                .POWEROFF(1'b1), .DATAOUT(q));
        end else begin : g_portable
            logic [15:0] mem [0:16383];
            logic [15:0] read_q;
            assign q = read_q;
            always_ff @(posedge clk) if (en) begin
                if (we[0]) mem[addr][3:0] <= d[3:0];
                if (we[1]) mem[addr][7:4] <= d[7:4];
                if (we[2]) mem[addr][11:8] <= d[11:8];
                if (we[3]) mem[addr][15:12] <= d[15:12];
                read_q <= |we ? 16'hxxxx : mem[addr];
            end
        end
    endgenerate
endmodule
