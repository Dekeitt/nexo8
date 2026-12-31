`timescale 1ns/1ps
// CPU on the SoC's bus, memories and UART. Prints the same trace as tb_cpu, so the
// same oracle applies. The UART runs at one bit per clock; the cycles it keeps the
// CPU waiting are reported apart, because they measure the baud rate, not the core.
module tb_system #(
    parameter ROM_FILE = "build/boot.hex",
    parameter USE_SPRAM = 0
);
    logic clk = 1'b0, rst = 1'b1;
    always #5 clk = ~clk;
    wire valid, wr, ready, err, halted, faulted, retire, z, c, done, tx, busy, events;
    wire [2:0] fault_code;
    wire [15:0] addr, pc, sp, retire_pc;
    wire [7:0] wdata, rdata, a, x, retire_opcode;
    wire rst_cpu = rst || !done;
    integer max_cycles, cycles = 0, uart_waits = 0, started = 0;
    integer reads = 0, writes = 0, retired = 0, stall_cycles = 0, idle_cycles = 0;
    logic stalled = 0, held_wr;
    logic [15:0] held_addr;
    logic [7:0] held_data;

    nexo8_cpu dut(.clk(clk), .rst(rst_cpu), .event_pending(events), .bus_valid(valid), .bus_write(wr),
        .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready), .bus_error(err),
        .bus_rdata(rdata), .halted(halted), .faulted(faulted), .fault_code(fault_code),
        .retire_valid(retire), .retire_pc(retire_pc), .retire_opcode(retire_opcode),
        .pc(pc), .sp(sp), .a(a), .x(x), .z(z), .c(c));
    nexo8_soc_bus #(.ROM_FILE(ROM_FILE), .USE_SPRAM(USE_SPRAM), .CLK_HZ(1), .BAUD(1))
        fabric(.clk(clk), .rst(rst), .uart_rx(1'b1), .valid(valid), .wr(wr), .addr(addr),
        .wdata(wdata), .ready(ready), .error(err), .rdata(rdata), .init_done(done),
`ifdef GPU_PORT // No Nexo2D here: its addresses fail. Older versions lack the port.
        .gpu_ready(1'b1), .gpu_error(1'b1), .gpu_rdata(8'h00), .dma_req(1'b0),
`endif
        .uart_tx(tx), .uart_busy(busy), .event_pending(events));

    initial begin
        if (!$value$plusargs("LIMIT=%d", max_cycles)) max_cycles = 250000;
        repeat (2) @(posedge clk);
        #2 rst = 1'b0;
    end

    always @(posedge clk) if (!rst_cpu) begin
        cycles = cycles + 1;
        if (stalled && (!valid || held_addr !== addr || held_wr !== wr ||
                        held_data !== wdata))
            $fatal(1,"valid/payload not stable under stall");
        stalled = valid && !ready;
        held_addr = addr; held_wr = wr; held_data = wdata;
        if (stalled) stall_cycles = stall_cycles + 1;
        if (!valid) idle_cycles = idle_cycles + 1;
        if (stalled && wr && addr == 16'hff00) uart_waits = uart_waits + 1;
        // The transmitter may only ever start on an accepted store to FF00.
        if (fabric.tx_start !== (valid && ready && wr && addr == 16'hff00))
            $fatal(1,"spurious UART access");
        if (fabric.tx_start) started = started + 1;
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
            $display("U %0d %0d", uart_waits, started);
            $display("C %0d %0d %0d %0d %0d %0d", cycles - uart_waits, retired,
                reads, writes, stall_cycles - uart_waits, idle_cycles);
            if (valid) $fatal(1,"bus active after stop");
            $finish;
        end
        if (cycles >= max_cycles) $fatal(1,"cycle budget exhausted");
    end
endmodule
