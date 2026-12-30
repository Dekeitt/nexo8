`timescale 1ns/1ps
module tb_bus #(
    parameter ROM_FILE = "build/boot.hex",
    parameter USE_SPRAM = 0
);
    logic clk = 0, rst = 1, valid = 0, wr = 0;
    logic [15:0] addr = 0;
    logic [7:0] wdata = 0;
    wire ready, error, done, tx, busy;
    wire [7:0] rdata;
    integer i, wait_cycles;
    nexo8_soc_bus #(.ROM_FILE(ROM_FILE), .USE_SPRAM(USE_SPRAM)) dut(
        .clk(clk), .rst(rst), .uart_rx(1'b1), .valid(valid), .wr(wr), .addr(addr), .wdata(wdata),
        .ready(ready), .error(error), .rdata(rdata), .init_done(done),
        .uart_tx(tx), .uart_busy(busy)
    );
    always #5 clk = ~clk;

    task automatic access(input logic write,
                          input logic [15:0] target,
                          input logic [7:0] data, expected,
                          input logic expect_error);
        begin
            @(negedge clk);
            valid = 1; wr = write; addr = target; wdata = data;
            wait_cycles = 0;
            @(posedge clk);
            while (!ready) begin
                wait_cycles = wait_cycles+1;
                if (wait_cycles > 3000) $fatal(1,"bus timeout");
                @(posedge clk);
            end
            if (error !== expect_error)
                $fatal(1,"permission mismatch at %h",target);
            if (!write && !expect_error && rdata !== expected)
                $fatal(1,"read %h got %h expected %h",target,rdata,expected);
            if (!expect_error && target < 16'h4000 && !write && wait_cycles != 1)
                $fatal(1,"synchronous read latency incorrect");
            if (!expect_error && write && target < 16'h4000 && wait_cycles != 0)
                $fatal(1,"RAM write should be accepted immediately");
            @(negedge clk); valid = 0;
        end
    endtask
    initial begin
        repeat (2) @(negedge clk); #1 rst = 0;
        wait(done);
        // Full visible memory, not just a sample: scrub all 8192 bytes.
        for (i=0;i<8192;i=i+1) access(0, 16'h2000+i, 0, 0, 0);
        // Full-address write/read pass catches swapped lanes and aliasing.
        for (i=0;i<8192;i=i+1)
            access(1,16'h2000+i,(i ^ (i>>8)) & 255,0,0);
        for (i=0;i<8192;i=i+1)
            access(0,16'h2000+i,0,(i ^ (i>>8)) & 255,0);
        access(1,16'h2000,8'haa,0,0);
        access(1,16'h2001,8'h55,0,0);
        access(0,16'h2000,0,8'haa,0);
        access(0,16'h2001,0,8'h55,0);
        access(0,16'h0000,0,8'h13,0); // LDX in default boot ROM
        access(0,16'h1fff,0,8'h00,0);
        access(1,16'h1fff,8'h12,0,1);
        access(0,16'h4000,0,0,1);
        access(1,16'h4000,8'h12,0,1);
        access(0,16'hff00,0,0,1);
        access(1,16'hff01,1,0,1);
        access(0,16'hff01,0,1,0);

        // Cancel a pending memory response before the acceptance edge.
        @(negedge clk); valid = 1; wr = 0; addr = 16'h2000;
        @(posedge clk); #1;
        if (!ready) $fatal(1,"no pending response");
        @(negedge clk); rst = 1; valid = 0;
        #1; if (ready) $fatal(1,"reset failed to cancel response");
        @(posedge clk); #1;
        if (done) $fatal(1,"reset did not restart scrub");
        @(negedge clk); #1 rst = 0;
        wait(done);
        // Second full scrub; old contents must not survive reset.
        for (i=0;i<8192;i=i+1) access(0,16'h2000+i,0,0,0);
        $display("PASS: whole RAM write/read, byte masks, map permissions and reset scrub (SPRAM=%0d)", USE_SPRAM);
        $finish;
    end
    initial begin #2000000; $fatal(1,"bus test timeout"); end
endmodule
