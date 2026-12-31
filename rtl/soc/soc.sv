`timescale 1ns/1ps
// Complete Nexo8 M2 SoC. The CPU is held in reset during RAM initialization.
module nexo8_soc #(
    parameter ROM_FILE = "build/boot.hex",
    parameter USE_SPRAM = 0,
    parameter integer CLK_HZ = 12_000_000,
    parameter integer BAUD = 115_200
)(
    input logic clk, rst, uart_rx,
    output wire uart_tx, uart_busy, init_done, halted, faulted,
    output wire [2:0] fault_code,
    output wire retire_valid,
    input wire fram_miso,
    output wire fram_cs_n, fram_sck, fram_mosi
);
    wire bus_valid, bus_write, bus_ready, bus_error, event_pending, sleeping;
    wire [15:0] bus_addr;
    wire [7:0] bus_rdata, bus_wdata;
    wire cpu_reset = rst || !init_done;
    nexo8_cpu cpu (
        .clk(clk), .rst(cpu_reset), .event_pending(event_pending), .sleeping(sleeping),
        .bus_valid(bus_valid), .bus_write(bus_write), .bus_addr(bus_addr),
        .bus_wdata(bus_wdata), .bus_ready(bus_ready), .bus_error(bus_error),
        .bus_rdata(bus_rdata), .halted(halted), .faulted(faulted),
        .fault_code(fault_code), .retire_valid(retire_valid),
        .retire_pc(), .retire_opcode(), .pc(), .sp(), .a(), .x(), .z(), .c()
    );
    nexo8_soc_bus #(.ROM_FILE(ROM_FILE), .USE_SPRAM(USE_SPRAM),
                    .CLK_HZ(CLK_HZ), .BAUD(BAUD)) fabric (
        .clk(clk), .rst(rst), .uart_rx(uart_rx), .valid(bus_valid), .wr(bus_write),
        .addr(bus_addr), .wdata(bus_wdata), .ready(bus_ready),
        .error(bus_error), .rdata(bus_rdata), .init_done(init_done),
        .uart_tx(uart_tx), .uart_busy(uart_busy), .event_pending(event_pending),
        .fram_miso(fram_miso), .fram_cs_n(fram_cs_n), .fram_sck(fram_sck), .fram_mosi(fram_mosi)
    );
endmodule
