`timescale 1ns/1ps
// Measurement top, not a product: the real CPU and SoC bus next to Nexo2D, to learn
// area and clock before touching the shared bus. A pin and a shift register stand in
// for the main RAM port of the block mover.
module nexo8_gpu_probe(
    input wire clk_12mhz, btn_n, uart_rx, dma_pin,
    output wire uart_tx, led_r_n, led_g_n,
    output wire [3:0] red, green, blue,
    output wire hsync, vsync, active
);
    wire clk;
    SB_GB clock_buffer(.USER_SIGNAL_TO_GLOBAL_BUFFER(clk_12mhz), .GLOBAL_BUFFER_OUTPUT(clk));
    logic [2:0] reset_pipe = 3'b111;
    logic [15:0] dma_shift;
    always_ff @(posedge clk) begin
        reset_pipe <= {reset_pipe[1:0], !btn_n};
        dma_shift <= {dma_shift[14:0], dma_pin};
    end
    wire rst = reset_pipe[2], init_done, halted, faulted, events, busy;
    wire valid, wr, ready, error, soc_ready, soc_error, gpu_ready, gpu_error, dma_req;
    wire [15:0] addr;
    wire [7:0] wdata, rdata, soc_rdata, gpu_rdata;
    wire [11:0] dma_addr;
    wire to_gpu = (addr[15] ^ addr[14]) || addr[15:8] == 8'hfe;
    assign ready = to_gpu ? gpu_ready : soc_ready;
    assign error = to_gpu ? gpu_error : soc_error;
    assign rdata = to_gpu ? gpu_rdata : soc_rdata;
    nexo8_cpu cpu(.clk(clk), .rst(rst || !init_done), .event_pending(events || gpu_event),
        .sleeping(), .irq_enabled(), .irq_active(), .bus_valid(valid), .bus_write(wr),
        .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready), .bus_error(error),
        .bus_rdata(rdata), .halted(halted), .faulted(faulted), .fault_code(),
        .retire_valid(), .retire_pc(), .retire_opcode(), .pc(), .sp(), .a(), .x(), .z(), .c());
    nexo8_soc_bus #(.USE_SPRAM(1)) fabric(.clk(clk), .rst(rst), .uart_rx(uart_rx),
        .valid(valid && !to_gpu), .wr(wr), .addr(addr), .wdata(wdata), .ready(soc_ready),
        .error(soc_error), .rdata(soc_rdata), .init_done(init_done), .uart_tx(uart_tx),
        .uart_busy(busy), .event_pending(events));
    wire gpu_event;
    nexo8_gpu #(.USE_SPRAM(1)) gpu(.clk(clk), .rst(rst), .valid(valid && to_gpu), .wr(wr),
        .addr(addr), .wdata(wdata), .ready(gpu_ready), .error(gpu_error), .rdata(gpu_rdata),
        .event_pending(gpu_event), .dma_req(dma_req), .dma_addr(dma_addr),
        .dma_grant(dma_req && dma_pin), .dma_q(dma_shift ^ {4'd0, dma_addr}),
        .red(red), .green(green), .blue(blue), .hsync(hsync), .vsync(vsync), .active(active));
    assign led_r_n = !faulted;
    assign led_g_n = !(halted && !busy);
endmodule
