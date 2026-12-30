`timescale 1ns/1ps
// Smallest complete machine, used only to estimate FPGA timing and area with the
// real memory in the critical paths. It is not the M2 SoC: no UART, no pinout.
// The retire ports are left open unless TRACE is set, which measures their cost.
module nexo8_timing_top #(
    parameter bit READ_AHEAD = 1'b1,
    parameter bit TRACE = 1'b0,
    parameter ROM_FILE = ""
) (
    input  logic       clk, rst_in, tx_ready_in,
    output logic       halted_out, faulted_out, tx_valid_out,
    output logic [7:0] tx_data_out,
    output logic       trace_out
);
    logic rst, tx_ready, valid, write, ready, error, halted, faulted, tx_valid;
    logic [15:0] addr, retire_pc;
    logic [7:0] wdata, rdata, tx_data, retire_opcode;
    logic retire_valid;
    // Pins are registered so that only internal paths are timed.
    always_ff @(posedge clk) begin
        rst <= rst_in; tx_ready <= tx_ready_in;
        halted_out <= halted; faulted_out <= faulted;
        tx_valid_out <= tx_valid; tx_data_out <= tx_data;
        trace_out <= TRACE && ^{retire_valid, retire_pc, retire_opcode};
    end
    nexo8_cpu cpu(.clk(clk), .rst(rst), .bus_valid(valid), .bus_write(write),
        .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready), .bus_error(error),
        .bus_rdata(rdata), .halted(halted), .faulted(faulted), .fault_code(),
        .retire_valid(retire_valid), .retire_pc(retire_pc),
        .retire_opcode(retire_opcode), .pc(), .sp(), .a(), .x(), .z(), .c());
    nexo8_memory #(.READ_AHEAD(READ_AHEAD), .ROM_FILE(ROM_FILE)) memory (
        .clk(clk), .rst(rst), .bus_valid(valid), .bus_write(write),
        .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready), .bus_error(error),
        .bus_rdata(rdata), .tx_valid(tx_valid), .tx_data(tx_data),
        .tx_ready(tx_ready));
endmodule
