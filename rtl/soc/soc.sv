`timescale 1ns/1ps
// Complete Nexo8 SoC: CPU, bus with its peripherals, and Nexo2D. The CPU is held in reset during RAM initialization.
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
    output wire fram_cs_n, fram_sck, fram_mosi,
    // 320x240 as 640x480 at 60 Hz if clk is 12.5625 MHz. One pixel per clock.
    output wire [3:0] red, green, blue,
    output wire hsync, vsync, active
);
    wire bus_valid, bus_write, bus_ready, bus_error, sleeping;
    wire bus_event, gpu_event;
    wire event_pending = bus_event || gpu_event;
    wire gpu_valid, gpu_ready, gpu_error, dma_req, dma_grant;
    wire [7:0] gpu_rdata;
    wire [11:0] dma_addr;
    wire [15:0] dma_q;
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
        .uart_tx(uart_tx), .uart_busy(uart_busy), .event_pending(bus_event),
        .fram_miso(fram_miso), .fram_cs_n(fram_cs_n), .fram_sck(fram_sck), .fram_mosi(fram_mosi),
        .gpu_valid(gpu_valid), .gpu_ready(gpu_ready), .gpu_error(gpu_error), .gpu_rdata(gpu_rdata),
        .dma_req(dma_req), .dma_addr(dma_addr), .dma_grant(dma_grant), .dma_q(dma_q)
    );
    nexo8_gpu #(.USE_SPRAM(USE_SPRAM)) gpu (
        .clk(clk), .rst(rst), .valid(gpu_valid), .wr(bus_write), .addr(bus_addr),
        .wdata(bus_wdata), .ready(gpu_ready), .error(gpu_error), .rdata(gpu_rdata),
        .event_pending(gpu_event), .dma_req(dma_req), .dma_addr(dma_addr),
        .dma_grant(dma_grant), .dma_q(dma_q), .red(red), .green(green), .blue(blue),
        .hsync(hsync), .vsync(vsync), .active(active)
    );
endmodule
