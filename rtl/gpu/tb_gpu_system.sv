`timescale 1ns/1ps
// The real SoC running a ROM. Prints the clocks between stores to 3FF0 and 3FF1 and
// until the block mover ends, then the final video memory and main RAM.
module tb_gpu_system #(parameter ROM_FILE = "build/boot.hex", USE_SPRAM = 0);
    logic clk = 0, rst = 1;
    always #5 clk = ~clk;
    wire halted, faulted;
    nexo8_soc #(.ROM_FILE(ROM_FILE), .USE_SPRAM(USE_SPRAM), .CLK_HZ(1), .BAUD(1)) dut(
        .clk(clk), .rst(rst), .uart_rx(1'b1), .uart_tx(), .uart_busy(), .init_done(),
        .halted(halted), .faulted(faulted), .fault_code(), .retire_valid(), .fram_miso(1'b1),
        .fram_cs_n(), .fram_sck(), .fram_mosi(), .red(), .green(), .blue(), .hsync(),
        .vsync(), .active());
    logic [15:0] vram [0:16383];       // snapshots, for either memory model
    logic [15:0] ram [0:4095];
    generate if (USE_SPRAM) begin : g_mem
        initial for (int i = 0; i < 16384; i++) dut.gpu.vram.g_spram.ram.mem[i] = 0;
        always @(posedge halted) begin
            wait (!dut.gpu.block_busy && !dut.gpu.vram.busy); @(negedge clk);
            for (int i = 0; i < 16384; i++) vram[i] = dut.gpu.vram.g_spram.ram.mem[i];
            for (int i = 0; i < 4096; i++) ram[i] = dut.fabric.ram.g_spram.ram.mem[i];
        end
    end else begin : g_mem
        initial for (int i = 0; i < 16384; i++) dut.gpu.vram.g_portable.mem[i] = 0;
        always @(posedge halted) begin
            wait (!dut.gpu.block_busy && !dut.gpu.vram.busy); @(negedge clk);
            for (int i = 0; i < 16384; i++) vram[i] = dut.gpu.vram.g_portable.mem[i];
            for (int i = 0; i < 4096; i++) ram[i] = dut.fabric.ram.g_portable.mem[i];
        end
    end endgenerate
    integer clocks = 0, start = 0, cpu_free = 0, finish = 0, n;
    wire store = dut.bus_valid && dut.bus_ready && dut.bus_write;
    always @(posedge clk) begin
        clocks = clocks + 1;
        if (faulted) $fatal(1, "CPU fault");
        if (store && dut.bus_addr == 16'h3ff0) start = clocks;
        if (store && dut.bus_addr == 16'h3ff1) cpu_free = clocks - start;
        if (cpu_free != 0 && finish == 0 && !dut.gpu.block_busy) finish = clocks - start;
    end
    initial begin
        repeat (3) @(negedge clk);
        rst = 0;
        wait (halted && !dut.gpu.block_busy && !dut.gpu.vram.busy);
        repeat (4) @(negedge clk);
        if (dut.gpu.late) $fatal(1, "a line was late");
        $display("CLOCKS %0d %0d", cpu_free, finish);
        for (n = 0; n < 16384; n = n + 1) $display("V %h", vram[n]);
        for (n = 0; n < 4096; n = n + 1) $display("M %h", ram[n]);
        $finish;
    end
    initial begin #50000000; $fatal(1, "timeout"); end
endmodule
