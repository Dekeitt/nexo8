`timescale 1ns/1ps
// Bus slave for the v0.1 map: 8 KiB ROM, 8 KiB RAM (synchronous block RAM) and
// the UART registers. Block RAM answers one cycle after it sees an address, so
// a plain slave needs two cycles per read. With READ_AHEAD, accepting address n
// starts the read of n+1 in the same block: sequential reads take one cycle.
//
// Only ROM and RAM are ever read ahead. FF00/FF01 are touched exclusively by the
// accepted request itself, so speculation can never have a side effect.
// ROM and RAM keep separate read-ahead addresses: a store, or a load from the
// other block, does not disturb the instruction stream.
module nexo8_memory #(
    parameter bit READ_AHEAD = 1'b1,
    parameter ROM_FILE = ""
) (
    input  logic        clk, rst,
    input  logic        bus_valid, bus_write,
    input  logic [15:0] bus_addr,
    input  logic [7:0]  bus_wdata,
    output logic        bus_ready, bus_error,
    output logic [7:0]  bus_rdata,
    // UART transmitter: a byte moves when valid && ready.
    output logic        tx_valid,
    output logic [7:0]  tx_data,
    input  logic        tx_ready
);
    logic rom_sel, ram_sel, tx_sel, status_sel;
    assign rom_sel = bus_addr[15:13] == 3'b000;
    assign ram_sel = bus_addr[15:13] == 3'b001;
    assign tx_sel = bus_addr == 16'hff00 && bus_write;
    assign status_sel = bus_addr == 16'hff01 && !bus_write;

    logic rom_ready, ram_ready;
    logic [7:0] rom_q, ram_q;
    nexo8_block #(.READ_AHEAD(READ_AHEAD), .INIT_FILE(ROM_FILE)) rom (
        .clk(clk), .rst(rst), .read(bus_valid && rom_sel && !bus_write),
        .write(1'b0), .addr(bus_addr[12:0]), .wdata(8'h00),
        .ready(rom_ready), .q(rom_q));
    nexo8_block #(.READ_AHEAD(READ_AHEAD), .INIT_FILE("")) ram (
        .clk(clk), .rst(rst), .read(bus_valid && ram_sel && !bus_write),
        .write(bus_valid && ram_sel && bus_write), .addr(bus_addr[12:0]),
        .wdata(bus_wdata), .ready(ram_ready), .q(ram_q));

    assign tx_valid = bus_valid && tx_sel;
    assign tx_data = bus_wdata;
    always_comb begin
        bus_error = 1'b0;
        bus_ready = 1'b1;
        if (ram_sel) bus_ready = bus_write || ram_ready;
        else if (rom_sel && !bus_write) bus_ready = rom_ready;
        else if (tx_sel) bus_ready = tx_ready;
        else if (!status_sel) bus_error = 1'b1; // unmapped or forbidden
    end
    assign bus_rdata = rom_sel ? rom_q : ram_sel ? ram_q : {7'h00, tx_ready};
endmodule

// One synchronous 8 KiB block with one read and one write port.
module nexo8_block #(
    parameter bit READ_AHEAD = 1'b1,
    parameter INIT_FILE = ""
) (
    input  logic        clk, rst, read, write,
    input  logic [12:0] addr,
    input  logic [7:0]  wdata,
    output logic        ready,
    output logic [7:0]  q
);
    logic [7:0] mem [0:8191];
    initial if (INIT_FILE != "") $readmemh(INIT_FILE, mem);

    logic [12:0] held, read_addr; // held = address whose byte is in q
    logic held_valid;
    assign ready = held_valid && held == addr;
    assign read_addr = (READ_AHEAD && ready) ? held + 13'd1 : addr;

    always_ff @(posedge clk) begin
        if (write) mem[addr] <= wdata;
        if (read) q <= mem[read_addr];
    end
    always_ff @(posedge clk) begin
        if (rst) held_valid <= 1'b0;
        else if (read) begin
            held <= read_addr;
            // Without read-ahead every byte is requested afresh.
            held_valid <= READ_AHEAD || !ready;
        end else if (write && ready) held_valid <= 1'b0; // q is now stale
    end
endmodule
