`timescale 1ns/1ps
// CPU plus the real block-RAM slave. Prints the same trace as tb_cpu, so the
// same oracle applies. WAIT delays the UART only: memory latency is the slave's.
module tb_system;
    parameter bit READ_AHEAD = 1'b1;
    logic clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;
    wire valid, wr, ready, err, halted, faulted, retire, z, c, tx_valid;
    wire [2:0] fault_code;
    wire [15:0] addr, pc, sp, retire_pc;
    wire [7:0] wdata, rdata, a, x, retire_opcode, tx_data;
    logic busy = 1'b0;
    integer i, max_wait, wait_left = 0, seed, max_cycles, cycles = 0;
    integer reads = 0, writes = 0, retired = 0, stall_cycles = 0, idle_cycles = 0;
    logic [31:0] prng;
    reg [4095:0] rom_path;
    logic stalled = 0, held_wr;
    logic [15:0] held_addr;
    logic [7:0] held_data;

    nexo8_cpu dut(.clk(clk), .rst(rst), .bus_valid(valid), .bus_write(wr),
        .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready), .bus_error(err),
        .bus_rdata(rdata), .halted(halted), .faulted(faulted), .fault_code(fault_code),
        .retire_valid(retire), .retire_pc(retire_pc), .retire_opcode(retire_opcode),
        .pc(pc), .sp(sp), .a(a), .x(x), .z(z), .c(c));
    nexo8_memory #(.READ_AHEAD(READ_AHEAD)) memory(.clk(clk), .rst(rst),
        .bus_valid(valid), .bus_write(wr), .bus_addr(addr), .bus_wdata(wdata),
        .bus_ready(ready), .bus_error(err), .bus_rdata(rdata),
        .tx_valid(tx_valid), .tx_data(tx_data), .tx_ready(!busy));

    initial begin
        if (!$value$plusargs("ROM=%s", rom_path)) $fatal(1,"+ROM= is required");
        if (!$value$plusargs("WAIT=%d", max_wait)) max_wait = 0;
        if (!$value$plusargs("SEED=%d", seed)) seed = 1;
        if (!$value$plusargs("LIMIT=%d", max_cycles)) max_cycles = 250000;
        prng = seed;
        #1; // after the memory's own initialisation
        $readmemh(rom_path, memory.rom.mem);
        for (i = 0; i < 8192; i = i + 1) memory.ram.mem[i] = 8'h00;
        repeat (2) @(posedge clk);
        #2 rst = 1'b0;
    end

    // The UART goes busy after each byte for 0..WAIT cycles.
    always @(posedge clk) begin
        if (!rst && tx_valid && !busy && max_wait > 0) begin
            prng = prng * 32'd1664525 + 32'd1013904223;
            wait_left = prng % (max_wait + 1);
            busy <= wait_left > 0;
        end else if (wait_left > 0) begin
            wait_left = wait_left - 1;
            busy <= wait_left > 0;
        end
    end

    always @(posedge clk) if (!rst) begin
        cycles = cycles + 1;
        if (stalled && (!valid || held_addr !== addr || held_wr !== wr ||
                        held_data !== wdata))
            $fatal(1,"valid/payload not stable under stall");
        stalled = valid && !ready;
        held_addr = addr; held_wr = wr; held_data = wdata;
        if (stalled) stall_cycles = stall_cycles + 1;
        if (!valid) idle_cycles = idle_cycles + 1;
        // The transmitter may only ever see an explicit store to FF00.
        if (tx_valid !== (valid && wr && addr == 16'hff00) ||
            (tx_valid && tx_data !== wdata)) $fatal(1,"spurious UART access");
        if (valid && ready) begin
            if (err) $display("E %s %04h", wr ? "W" : "R", addr);
            else if (wr) begin
                writes = writes + 1; $display("B W %04h %02h", addr, wdata);
            end else begin
                reads = reads + 1; $display("B R %04h %02h", addr, rdata);
            end
        end
        #1;
        if (retire) begin
            retired = retired + 1;
            $display("R %04h %02h %04h %04h %02h %02h %0d %0d %0d",
                retire_pc, retire_opcode, pc, sp, a, x, z, c, halted);
        end
        if (faulted || halted) begin
            if (faulted) $display("F %0d %04h %04h %02h %02h %0d %0d",
                                  fault_code, pc, sp, a, x, z, c);
            $display("C %0d %0d %0d %0d %0d %0d",
                cycles, retired, reads, writes, stall_cycles, idle_cycles);
            if (valid) $fatal(1,"bus active after stop");
            $finish;
        end
        if (cycles >= max_cycles) $fatal(1,"cycle budget exhausted");
    end
endmodule
