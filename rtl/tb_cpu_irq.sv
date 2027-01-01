`timescale 1ns/1ps
// Random programs, wait states and event line. Prints the state after each
// retirement and the event level sampled with it, for the emulator to replay.
module tb_cpu_irq;
    logic clk = 1'b0, rst = 1'b1, event_pending = 1'b0, hold = 1'b0, sampled, slept;
    wire valid, wr, retire, z, c, sleeping, irq_enabled, irq_active, faulted;
    wire [15:0] addr, pc, sp;
    wire [7:0] wdata, a, x;
    logic [7:0] rom [0:8191];
    logic [7:0] ram [0:8191];
    string rom_file;
    integer seed, idle = 0;
    // Undriven data while the bus is off or stalled must never matter.
    wire ready = valid && !hold;
    wire [7:0] rdata = !ready ? 8'hxx : addr[13] ? ram[addr[12:0]] : rom[addr[12:0]];
    nexo8_cpu dut(.clk(clk), .rst(rst), .event_pending(event_pending), .sleeping(sleeping),
        .irq_enabled(irq_enabled), .irq_active(irq_active), .bus_valid(valid),
        .bus_write(wr), .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready),
        .bus_error(1'b0), .bus_rdata(rdata), .halted(), .faulted(faulted), .fault_code(),
        .retire_valid(retire), .retire_pc(), .retire_opcode(),
        .pc(pc), .sp(sp), .a(a), .x(x), .z(z), .c(c));
    always #5 clk = ~clk;
    always @(negedge clk) begin
        hold = $urandom(seed) % 4 == 0;
        if ($urandom(seed) % 12 == 0) event_pending = !event_pending;
    end
    always @(posedge clk) if (!rst) begin
        sampled = event_pending; slept = sleeping;
        if (ready && wr) ram[addr[12:0]] <= wdata;
        if (faulted) $fatal(1, "CPU fault");
        // Interrupt entry and return take one cycle each; only WFE waits longer.
        idle = (valid || sleeping) ? 0 : idle + 1;
        if (idle > 1) $fatal(1, "bus idle for %0d cycles", idle);
        #1;
        if (slept && sleeping == sampled) $fatal(1, "WFE must end on an event, and only then");
        if (retire) $display("R %h %h %h %h %h %h %h %h %h", pc, sp, a, x, z, c,
                             irq_enabled, irq_active, sampled);
    end
    initial begin
        if (!$value$plusargs("ROM=%s", rom_file)) $fatal(1, "missing ROM");
        if (!$value$plusargs("SEED=%d", seed)) seed = 1;
        $readmemh(rom_file, rom);
        for (integer i = 0; i < 8192; i = i + 1) ram[i] = 8'h00;
        repeat (2) @(negedge clk);
        rst = 1'b0;
        repeat (4000) @(negedge clk);
        for (integer i = 0; i < 1024; i = i + 16) begin
            $write("M");
            for (integer j = 0; j < 16; j = j + 1) $write(" %h", ram[i+j]);
            $write("\n");
        end
        $finish;
    end
endmodule
