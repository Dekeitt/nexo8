`timescale 1ns/1ps
// The memories of rtl/soc/memory.sv and rtl/gpu/vram.sv for a chip: same modules, same
// contract. Five SRAM blocks of 8 KiB replace the FPGA's RAM, and the ROM is logic.
//
// Little is asked of a block. It has one port, which reads 64 bits or writes any bytes of
// them, and its output is only right in the cycle after a read.
module nexo8_bank #(parameter BLOCKS = 1)(
    input logic clk, en,
    input logic [$clog2(BLOCKS)+11:0] addr,    // of a 16-bit word
    input logic [1:0] we,                      // bytes; none to read
    input logic [15:0] d,
    output wire [15:0] q                       // only in the cycle after a read
);
    logic [$clog2(BLOCKS)+11:0] at;
    always_ff @(posedge clk) if (en && we == 2'b00) at <= addr;
    wire [63:0] rows [0:BLOCKS-1];
    // 'at' without its lower 12 bits is the block.
    wire [63:0] row = rows[at >> 12];
    assign q = row[{at[1:0], 4'd0} +: 16];
    genvar i;
    generate for (i = 0; i < BLOCKS; i = i + 1) begin : g_block
        // The clock of a block only moves when it is used.
        wire used = en && (addr >> 12) == i;
        wire block_clk;
        nexo8_clock_gate gate (.clk(clk), .en(used), .gated(block_clk));
        nexo8_sram block (
            .clk0(block_clk), .csb0(!used), .web0(we == 2'b00),
            .wmask0({6'd0, we} << {addr[1:0], 1'b0}), .addr0(addr[11:2]),
            .din0({4{d}}), .dout0(rows[i]));
    end endgenerate
endmodule

module nexo8_ram #(parameter USE_SPRAM = 0)(
    input logic clk, en,
    input logic [11:0] addr,
    input logic [1:0] we,
    input logic [15:0] d,
    output wire [15:0] q
);
    // The bus counts on the last word read, however long ago it was.
    logic fresh;
    logic [15:0] held;
    wire [15:0] now;
    assign q = fresh ? now : held;
    always_ff @(posedge clk) begin
        fresh <= en && we == 2'b00;
        if (fresh) held <= now;
    end
    generate
`ifdef CHIP_BLOCKS
        nexo8_bank #(.BLOCKS(1)) bank (.clk(clk), .en(en), .addr(addr), .we(we), .d(d), .q(now));
`else
        // For simulation: what a block does not promise is unknown. The words are where
        // the test benches of the FPGA memories look for them.
        if (1) begin : g_portable
            logic [15:0] mem [0:4095];
            logic [15:0] answer;
            assign now = answer;
            always_ff @(posedge clk) begin
                answer <= en && we == 2'b00 ? mem[addr] : 16'hxxxx;
                if (en && we[0]) mem[addr][7:0] <= d[7:0];
                if (en && we[1]) mem[addr][15:8] <= d[15:8];
            end
        end
`endif
    endgenerate
endmodule

// The block mover can write single pixels, half a byte. A block cannot, so such a write
// reads the word first and puts it back whole in the next cycle that nobody uses. `busy`
// keeps the mover, and only the mover, waiting until then.
module nexo8_vram #(parameter USE_SPRAM = 0)(
    input logic clk, en,
    input logic [13:0] addr,
    input logic [3:0] we,
    input logic [15:0] d,
    output wire [15:0] q,
    output wire busy
);
    wire [1:0] whole = {we[3] && we[2], we[1] && we[0]};
    wire part = whole != {we[3] || we[2], we[1] || we[0]};
    logic merging, waiting, forward;
    logic [13:0] late_at;
    logic [15:0] late;                 // the word to put back
    logic [3:0] pixels;                // of it, the ones that were written
    logic [1:0] late_bytes;            // and the bytes that are still due
    wire [15:0] now;
    wire [15:0] merged = merging ? {pixels[3] ? late[15:12] : now[15:12],
                                    pixels[2] ? late[11:8] : now[11:8],
                                    pixels[1] ? late[7:4] : now[7:4],
                                    pixels[0] ? late[3:0] : now[3:0]} : late;
    assign busy = merging || waiting;
    assign q = {forward && late_bytes[1] ? late[15:8] : now[15:8],
                forward && late_bytes[0] ? late[7:0] : now[7:0]};
    wire same = busy && addr == late_at;
    always_ff @(posedge clk) begin
        merging <= en && part;
        waiting <= en && busy;
        forward <= en && same;
        if (en && part) begin
            late_at <= addr; late <= d; pixels <= we; late_bytes <= 2'b11;
        end else if (en && busy) begin
            late <= merged;
            if (same) late_bytes <= late_bytes & ~whole;   // overwritten meanwhile
        end
    end
    wire bank_en = en || busy;
    wire [13:0] bank_addr = en ? addr : late_at;
    wire [1:0] bank_we = !en ? late_bytes : part ? 2'b00 : whole;
    wire [15:0] bank_d = en ? d : merged;
    generate
`ifdef CHIP_BLOCKS
        nexo8_bank #(.BLOCKS(4)) bank (.clk(clk), .en(bank_en), .addr(bank_addr),
            .we(bank_we), .d(bank_d), .q(now));
`else
        if (1) begin : g_portable
            logic [15:0] mem [0:16383];
            logic [15:0] answer;
            assign now = answer;
            always_ff @(posedge clk) begin
                if (en && part && busy) $fatal(1, "a pixel write came while busy");
                answer <= bank_en && bank_we == 2'b00 ? mem[bank_addr] : 16'hxxxx;
                if (bank_en && bank_we[0]) mem[bank_addr][7:0] <= bank_d[7:0];
                if (bank_en && bank_we[1]) mem[bank_addr][15:8] <= bank_d[15:8];
            end
        end
`endif
    endgenerate
endmodule

// Fixed when the chip is made. Synthesis turns it into gates, one circuit for each bit: a
// single one for the eight shares more, but its wires are twice as long and do not fit.
(* keep_hierarchy *)
module nexo8_rom_bit #(parameter ROM_FILE = "build/boot.hex", BIT = 0)(
    input logic [12:0] addr,
    output wire q
);
    logic [7:0] mem [0:8191];
    initial $readmemh(ROM_FILE, mem);
    wire [7:0] word = mem[addr];
    assign q = word[BIT];
endmodule

module nexo8_rom #(parameter ROM_FILE = "build/boot.hex")(
    input logic clk, en,
    input logic [12:0] addr,
    output logic [7:0] q
);
    wire [7:0] word;
    genvar i;
    generate for (i = 0; i < 8; i = i + 1) begin : g_bit
        nexo8_rom_bit #(.ROM_FILE(ROM_FILE), .BIT(i)) one (.addr(addr), .q(word[i]));
    end endgenerate
    always_ff @(posedge clk) if (en) q <= word;
endmodule
