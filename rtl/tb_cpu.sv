`timescale 1ns/1ps
// Simulation-only memory model, handshake assertions and retirement/bus trace.
module tb_cpu;
    logic clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;
    wire valid, wr, halted, faulted, retire, z, c;
    wire [2:0] fault_code;
    wire [15:0] addr, pc, sp, retire_pc;
    wire [7:0] wdata, a, x, retire_opcode;
    logic ready = 1'b0, err = 1'b0;
    logic [7:0] rdata = 8'h00;
    nexo8_cpu dut(.clk(clk), .rst(rst), .event_pending(1'b0), .bus_valid(valid), .bus_write(wr),
        .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready), .bus_error(err),
        .bus_rdata(rdata), .halted(halted), .faulted(faulted), .fault_code(fault_code),
        .retire_valid(retire), .retire_pc(retire_pc), .retire_opcode(retire_opcode),
        .pc(pc), .sp(sp), .a(a), .x(x), .z(z), .c(c));

    logic [7:0] rom [0:8191];
    logic [7:0] ram [0:8191];
    reg [4095:0] rom_path;
    integer i, max_wait, wait_left, seed, max_cycles, cycles = 0, transfers = 0;
    integer reads = 0, writes = 0, retired = 0, stall_cycles = 0, idle_cycles = 0;
    logic pending = 0, stalled = 0;
    logic saved_wr, held_wr;
    logic [15:0] saved_addr, held_addr;
    logic [7:0] saved_data, held_data;
    logic [31:0] prng;

    initial begin
        if (!$value$plusargs("ROM=%s", rom_path)) $fatal(1,"+ROM= is required");
        if (!$value$plusargs("WAIT=%d", max_wait)) max_wait = 0;
        if (!$value$plusargs("SEED=%d", seed)) seed = 1;
        if (!$value$plusargs("LIMIT=%d", max_cycles)) max_cycles = 250000;
        if (max_wait < 0 || max_wait > 100) $fatal(1,"WAIT must be 0..100");
        prng = seed;
        for (i=0;i<8192;i=i+1) ram[i] = 8'h00;
        $readmemh(rom_path, rom);
        repeat (2) @(posedge clk);
        // Release after a rising edge, before the next response falling edge.
        #2 rst = 1'b0;
    end

    // Memory response driven before the rising sampling edge. A request may
    // experience a deterministic random number of wait cycles from 0..WAIT.
    always @(negedge clk) begin
        ready = 1'b0;
        err = 1'b0;
        rdata = 8'h00;
        if (rst) begin
            pending = 0;
        end else if (valid) begin
            if (!pending) begin
                pending = 1;
                saved_addr = addr; saved_wr = wr; saved_data = wdata;
                prng = prng * 32'd1664525 + 32'd1013904223;
                wait_left = prng % (max_wait + 1);
            end else if (saved_addr !== addr || saved_wr !== wr ||
                         saved_data !== wdata) begin
                $fatal(1,"request payload changed before acceptance");
            end
            if (wait_left > 0) wait_left = wait_left - 1;
            else begin
                ready = 1'b1;
                if (wr) begin
                    err = !((addr >= 16'h2000 && addr < 16'h4000) || addr == 16'hff00);
                end else if (addr < 16'h2000) rdata = rom[addr];
                else if (addr < 16'h4000) rdata = ram[addr - 16'h2000];
                else if (addr == 16'hff01) rdata = 8'h01;
                else err = 1'b1;
            end
        end else if (pending) $fatal(1,"request disappeared before ready");
    end

    // Observe at the acceptance edge, before the CPU's NBA state update.
    always @(posedge clk) begin
        if (!rst) begin
            cycles = cycles + 1;
            if (stalled && (!valid || held_addr !== addr || held_wr !== wr ||
                            held_data !== wdata))
                $fatal(1,"valid/payload not stable under stall");
            if (valid && !ready) begin
                stalled = 1; held_addr = addr; held_wr = wr; held_data = wdata;
                stall_cycles = stall_cycles + 1;
            end else stalled = 0;
            if (!valid) idle_cycles = idle_cycles + 1;
            if (valid && ready) begin
                pending = 0;
                transfers = transfers + 1;
                if (err)
                    $display("E %s %04h", wr ? "W" : "R", addr);
                else if (wr) begin
                    writes = writes + 1;
                    $display("B W %04h %02h", addr, wdata);
                    if (addr < 16'h4000) ram[addr - 16'h2000] <= wdata;
                end else begin
                    reads = reads + 1;
                    $display("B R %04h %02h", addr, rdata);
                end
            end

            // Architectural state and retirement outputs are sampled after NBA.
            #1;
            if (retire) begin
                retired = retired + 1;
                $display("R %04h %02h %04h %04h %02h %02h %0d %0d %0d",
                    retire_pc, retire_opcode, pc, sp, a, x, z, c, halted);
            end
            if (faulted || halted) begin
                if (faulted)
                    $display("F %0d %04h %04h %02h %02h %0d %0d",
                        fault_code, pc, sp, a, x, z, c);
                $display("C %0d %0d %0d %0d %0d %0d",
                    cycles, retired, reads, writes, stall_cycles, idle_cycles);
                if (valid || (faulted && halted)) $fatal(1,"invalid terminal state");
                // STOP is sticky and causes no bus traffic.
                repeat (3) begin
                    @(posedge clk); #1;
                    if (valid || retire || !(halted || faulted))
                        $fatal(1,"STOP did not remain quiescent");
                end
                $finish;
            end
            if (cycles >= max_cycles) $fatal(1,"cycle budget exhausted");
        end else begin
            stalled = 0;
        end
    end
endmodule
