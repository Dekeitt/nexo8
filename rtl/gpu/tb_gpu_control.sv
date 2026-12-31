`timescale 1ns/1ps
// Nexo2D register contract: which accesses fail, the three events with their mask
// and acknowledge, the late flag, and the stall while a block moves.
module tb_gpu_control;
    logic clk = 0, rst = 1, valid = 0, wr = 0, seen;
    always #5 clk = ~clk;
    logic [15:0] addr = 0;
    logic [7:0] wdata = 0, got;
    wire ready, error, event_pending;
    wire [7:0] rdata;
    integer n, waited, expected;
    nexo8_gpu dut(.clk(clk), .rst(rst), .valid(valid), .wr(wr), .addr(addr), .wdata(wdata),
        .ready(ready), .error(error), .rdata(rdata), .event_pending(event_pending),
        .dma_req(), .dma_addr(), .dma_grant(1'b0), .dma_q(16'd0), .red(), .green(), .blue(),
        .hsync(), .vsync(), .active());
    task automatic access(input logic write, input logic [15:0] at, input logic [7:0] data,
                          input logic fails);
        begin
            valid = 1; wr = write; addr = at; wdata = data; waited = 0;
            #1;
            while (!ready) begin @(negedge clk); #1; waited = waited + 1; end
            if (error !== fails) $fatal(1, "write=%b %h: error=%b", write, at, error);
            got = rdata;
            @(negedge clk); valid = 0;
        end
    endtask
    task automatic status(input logic [7:0] value);
        begin
            access(0, 16'hfe0d, 0, 0);
            if (got !== value) $fatal(1, "events %h, expected %h", got, value);
        end
    endtask
    task automatic pending(input logic value);
        begin #1; if (event_pending !== value) $fatal(1, "event_pending is not %b", value); end
    endtask

    initial begin
        repeat (3) @(negedge clk);
        rst = 0;
        status(0);
        access(0, 16'hfe0f, 0, 0);
        if (got !== 0) $fatal(1, "mask after reset");
        access(1, 16'hfe19, 1, 0);          // defined registers for the moves below
        // Every register address, read and written; only GO is left for later.
        for (n = 0; n < 32; n = n + 1) begin
            access(0, 16'hfe00 + n, 0, !(n >= 12 && n <= 15));
            if (n != 30) access(1, 16'hfe00 + n, 0, n == 14 || n == 19 || n == 31);
        end
        access(0, 16'h3fff, 0, 1); access(0, 16'hc000, 0, 1); access(1, 16'hc000, 0, 1);
        access(0, 16'hfdff, 0, 1); access(1, 16'hfe20, 0, 1); access(0, 16'hff00, 0, 1);
        access(1, 16'h4000, 8'h5a, 0); access(1, 16'hbfff, 8'ha5, 0);
        access(0, 16'h4000, 0, 0); if (got !== 8'h5a) $fatal(1, "first byte");
        access(0, 16'hbfff, 0, 0); if (got !== 8'ha5) $fatal(1, "last byte");

        // Block event, and a register write that waits for the block to end.
        access(1, 16'hfe0d, 8'h87, 0); status(0);
        access(1, 16'hfe17, 8'h50, 0); access(1, 16'hfe18, 200, 0); access(1, 16'hfe19, 1, 0);
        access(1, 16'hfe1e, 1, 0);
        access(0, 16'hfe0e, 0, 0); if (got !== 1) $fatal(1, "not busy");
        status(0);
        access(1, 16'hfe18, 3, 0);
        if (waited < 150) $fatal(1, "a register changed during a move");
        access(0, 16'hfe0e, 0, 0); if (got !== 0) $fatal(1, "still busy");
        status(4); pending(0);
        access(1, 16'hfe0f, 8'hff, 0);
        access(0, 16'hfe0f, 0, 0); if (got !== 7) $fatal(1, "mask reads %h", got);
        pending(1);
        access(1, 16'hfe0f, 3, 0); pending(0);
        access(1, 16'hfe0d, 3, 0); status(4);
        access(1, 16'hfe0d, 4, 0); status(0);

        // Line event: only once the requested line is composed, then vertical blank.
        access(1, 16'hfe0c, 100, 0);
        access(1, 16'hfe00, 8'h0f, 0);
        @(posedge dut.frame_start);
        @(negedge clk); access(1, 16'hfe0d, 8'h87, 0);
        seen = 0;
        while (!seen) begin
            @(negedge clk); #1;
            if (event_pending) begin
                seen = 1;
                if (dut.painting) $fatal(1, "line event before the line was ready");
                access(0, 16'hfe0c, 0, 0);
                if (got !== 100) $fatal(1, "line event at line %0d", got);
            end
        end
        status(2);
        access(1, 16'hfe0d, 2, 0); pending(0);
        wait (event_pending);
        if (dut.v !== 480) $fatal(1, "vertical blank event at output line %0d", dut.v);
        @(negedge clk); status(1);
        if (dut.line !== 239) $fatal(1, "vertical blank after line %0d", dut.line);
        access(1, 16'hfe0d, 1, 0); status(0);

        // Late flag: hold the painter as if it had not finished.
        @(posedge dut.frame_start); @(negedge clk);
        force dut.painting = 1'b1;
        @(posedge dut.compose); @(negedge clk);
        release dut.painting;
        access(0, 16'hfe0d, 0, 0); if (!got[7]) $fatal(1, "late line not reported");
        access(1, 16'hfe0d, 7, 0);
        access(0, 16'hfe0d, 0, 0); if (!got[7]) $fatal(1, "late flag lost");
        rst = 1; @(negedge clk); rst = 0; status(0); pending(0);
        $display("PASS register contract, events and late flag");
        $finish;
    end
    initial begin #20000000; $fatal(1, "timeout"); end
endmodule
