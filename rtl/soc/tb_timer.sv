`timescale 1ns/1ps
module tb_timer;
    logic clk=0,rst=1,capture=0;
    wire [7:0] low,high;
    wire tick_due;
    nexo8_timer #(.CLK_HZ(2000)) dut(.*);
    always #5 clk=~clk;
    initial begin
        repeat(3) @(negedge clk); rst=0;
        @(negedge clk); if(low!==0) $fatal(1,"early tick");
        @(negedge clk); if(low!==1) $fatal(1,"divider failed");
        repeat(508) @(negedge clk);
        if(low!==8'hff || high!==0) $fatal(1,"counter at ff");
        capture=1; @(negedge clk); capture=0;
        @(negedge clk);
        if(low!==0 || high!==0) $fatal(1,"snapshot not coherent across carry");
        capture=1; @(negedge clk); capture=0;
        if(high!==1) $fatal(1,"snapshot not refreshed");
        repeat(2*(65536-256)-1) @(negedge clk);
        if(low!==0 || dut.ticks!==0) $fatal(1,"rollover failed");
        capture=1; @(negedge clk); capture=0;
        if(high!==0) $fatal(1,"snapshot after wrap failed");
        rst=1; @(negedge clk);
        if(low!==0 || high!==0) $fatal(1,"reset failed");
        $display("PASS: timer divider, coherent snapshot, 16-bit rollover and reset"); $finish;
    end
    initial begin #2000000; $fatal(1,"timer timeout"); end
endmodule
