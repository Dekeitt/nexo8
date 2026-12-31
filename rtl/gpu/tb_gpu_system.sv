`timescale 1ns/1ps
// The real CPU, SoC bus and Nexo2D running a ROM. Prints the clocks between stores
// to 3FF0 and 3FF1, then the final video memory and main RAM.
// Main RAM serves the block mover only when the CPU leaves it free, which is how
// the shared bus is meant to do it.
module tb_gpu_system #(parameter ROM_FILE = "build/boot.hex");
    logic clk = 0, rst = 1;
    always #5 clk = ~clk;
    wire valid, wr, soc_ready, soc_error, gpu_ready, gpu_error, done, halted, faulted;
    wire events, gpu_event, dma_req, active;
    wire [15:0] addr;
    wire [7:0] wdata, soc_rdata, gpu_rdata;
    wire [11:0] dma_addr;
    wire to_gpu = (addr[15] ^ addr[14]) || addr[15:8] == 8'hfe;
    wire ready = to_gpu ? gpu_ready : soc_ready;
    nexo8_cpu cpu(.clk(clk), .rst(rst || !done), .event_pending(events || gpu_event),
        .sleeping(), .irq_enabled(), .irq_active(), .bus_valid(valid), .bus_write(wr),
        .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready),
        .bus_error(to_gpu ? gpu_error : soc_error), .bus_rdata(to_gpu ? gpu_rdata : soc_rdata),
        .halted(halted), .faulted(faulted), .fault_code(), .retire_valid(), .retire_pc(),
        .retire_opcode(), .pc(), .sp(), .a(), .x(), .z(), .c());
    nexo8_soc_bus #(.ROM_FILE(ROM_FILE), .CLK_HZ(1), .BAUD(1)) fabric(.clk(clk), .rst(rst),
        .uart_rx(1'b1), .valid(valid && !to_gpu), .wr(wr), .addr(addr), .wdata(wdata),
        .ready(soc_ready), .error(soc_error), .rdata(soc_rdata), .init_done(done),
        .uart_tx(), .uart_busy(), .event_pending(events));
    wire dma_grant = dma_req && !fabric.ram_en;
    logic [15:0] dma_q;
    always @(posedge clk) dma_q <= dma_grant ? fabric.ram.g_portable.mem[dma_addr] : 16'hxxxx;
    nexo8_gpu gpu(.clk(clk), .rst(rst), .valid(valid && to_gpu), .wr(wr), .addr(addr),
        .wdata(wdata), .ready(gpu_ready), .error(gpu_error), .rdata(gpu_rdata),
        .event_pending(gpu_event), .dma_req(dma_req), .dma_addr(dma_addr),
        .dma_grant(dma_grant), .dma_q(dma_q), .red(), .green(), .blue(), .hsync(),
        .vsync(), .active(active));
    integer clocks = 0, start = 0, cpu_free = 0, finish = 0, n;
    wire store = valid && ready && wr;
    always @(posedge clk) begin
        clocks = clocks + 1;
        if (faulted) $fatal(1, "CPU fault");
        if (store && addr == 16'h3ff0) start = clocks;
        if (store && addr == 16'h3ff1) cpu_free = clocks - start;
        if (cpu_free != 0 && finish == 0 && !gpu.block_busy) finish = clocks - start;
    end
    initial begin
        for (n = 0; n < 16384; n = n + 1) gpu.vram.g_portable.mem[n] = 16'h0000;
        repeat (3) @(negedge clk);
        rst = 0;
        wait (halted && !gpu.block_busy);
        repeat (4) @(negedge clk);
        if (gpu.late) $fatal(1, "a line was late");
        $display("CLOCKS %0d %0d", cpu_free, finish);
        for (n = 0; n < 16384; n = n + 1) $display("V %h", gpu.vram.g_portable.mem[n]);
        for (n = 0; n < 4096; n = n + 1) $display("M %h", fabric.ram.g_portable.mem[n]);
        $finish;
    end
    initial begin #50000000; $fatal(1, "timeout"); end
endmodule
