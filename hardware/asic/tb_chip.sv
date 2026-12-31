`timescale 1ns/1ps
// The netlist of the whole chip in step with its RTL. NexoOS starts, runs the program
// `scene` from the disk and stops. Every output must be the same at every clock edge, and
// so must the contents of the SRAM blocks at the end. +VCD=file writes down what each net does
// in 16 lines of the picture, with +idle while NexoOS waits for a key, or with +scene.
module tb_chip #(parameter ROM_FILE = "", DISK_FILE = "");
    localparam BIT = 109;       // 12.5625 MHz / 115200
    logic clk = 0, rst = 1, rx = 1;
    always #5 clk = ~clk;
    wire cs, sck, mosi, miso;
    tb_fram_model media(.cs_n(cs), .sck(sck), .mosi(mosi), .miso(miso));
    wire [26:0] want, got;
    assign {cs, sck, mosi} = want[2:0];
    nexo8_soc #(.ROM_FILE(ROM_FILE), .CLK_HZ(12_562_500)) dut (.clk(clk), .rst(rst), .uart_rx(rx), .fram_miso(miso),
        .uart_tx(want[26]), .uart_busy(want[25]), .init_done(want[24]), .halted(want[23]), .faulted(want[22]),
        .fault_code(want[21:19]), .retire_valid(want[18]), .red(want[17:14]), .green(want[13:10]), .blue(want[9:6]),
        .hsync(want[5]), .vsync(want[4]), .active(want[3]), .fram_cs_n(want[2]), .fram_sck(want[1]), .fram_mosi(want[0]));
    nexo8_gates gates (.clk(clk), .rst(rst), .uart_rx(rx), .fram_miso(miso),
        .uart_tx(got[26]), .uart_busy(got[25]), .init_done(got[24]), .halted(got[23]), .faulted(got[22]),
        .fault_code(got[21:19]), .retire_valid(got[18]), .red(got[17:14]), .green(got[13:10]), .blue(got[9:6]),
        .hsync(got[5]), .vsync(got[4]), .active(got[3]), .fram_cs_n(got[2]), .fram_sck(got[1]), .fram_mosi(got[0]));
    integer edges = 0, colours = 0, n, k, use_ram = 0, use_video = 0, first = 0;
    logic [11:0] last = 0;
    string vcd, typed = "run scene\r";
    always @(posedge clk) begin
        edges = edges + 1;
        if (edges > 8 && got !== want) begin
            $display("MISMATCH at clock %0d: gates %b, RTL %b", edges, got, want); $fatal(1);
        end
        if (dut.fabric.ram.en) use_ram = use_ram + 1;
        if (dut.gpu.vram.bank_en) use_video = use_video + 1;
        if (want[3] && want[17:6] != last) begin colours = colours + 1; last = want[17:6]; end
    end
    // A block against the same rows of a memory of the RTL.
`define SAME(PATH, HIGH, MEMORY) for (n = 0; n < 1024; n = n + 1) \
        if (gates.\PATH .mem[n] !== {MEMORY[{HIGH, n[9:0], 2'd3}], MEMORY[{HIGH, n[9:0], 2'd2}], \
                                     MEMORY[{HIGH, n[9:0], 2'd1}], MEMORY[{HIGH, n[9:0], 2'd0}]}) wrong = wrong + 1;
    integer wrong = 0;
    task report(input string what);
        begin
            $display("%s: %0d clocks, %0d RAM and %0d video memory accesses, %0d changes of colour",
                     what, edges - first, use_ram, use_video, colours);
            first = edges; use_ram = 0; use_video = 0; colours = 0;
        end
    endtask
    task record;
        begin
            void'($value$plusargs("VCD=%s", vcd));
            wait (dut.gpu.v == 10'd100); @(negedge clk);
            first = edges; use_ram = 0; use_video = 0; colours = 0;
            $dumpfile(vcd); $dumpvars(1, gates);
            repeat (12800) @(negedge clk);
            report("Recorded"); $display("STEPS %0d", edges); $finish;
        end
    endtask
    initial begin
        $readmemh(DISK_FILE, media.mem);
        repeat (5) @(negedge clk); rst = 0;
        wait (dut.sleeping); wait (dut.uart_busy === 0 && dut.sleeping);
        report("Start of NexoOS");
        if ($test$plusargs("idle")) record;
        for (n = 0; n < typed.len(); n = n + 1) begin
            @(negedge clk) rx = 0; repeat (BIT) @(negedge clk);
            for (k = 0; k < 8; k = k + 1) begin rx = typed[n] >> k; repeat (BIT) @(negedge clk); end
            rx = 1; repeat (BIT) @(negedge clk);
        end
        wait (dut.halted && !dut.gpu.block_busy);
        report("Program loaded and scene drawn");
        if ($test$plusargs("scene")) record;
        repeat (210000) @(negedge clk);
        report("One frame of the scene, CPU stopped");
        if (dut.gpu.late) $fatal(1, "a line was late");
        `SAME(gpu.vram.bank.g_block[0].block , 2'd0, dut.gpu.vram.g_portable.mem)
        `SAME(gpu.vram.bank.g_block[1].block , 2'd1, dut.gpu.vram.g_portable.mem)
        `SAME(gpu.vram.bank.g_block[2].block , 2'd2, dut.gpu.vram.g_portable.mem)
        `SAME(gpu.vram.bank.g_block[3].block , 2'd3, dut.gpu.vram.g_portable.mem)
        `SAME(fabric.ram.bank.g_block[0].block , 1'b0, dut.fabric.ram.g_portable.mem)
        if (wrong != 0) $fatal(1, "%0d rows of the SRAM blocks are different", wrong);
        $display("STEPS %0d", edges); $finish;
    end
endmodule
