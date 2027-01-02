`timescale 1ns/1ps
module tb_uart;
    localparam integer T=10;
    integer DIV=104;
    wire [7:0] last=DIV-1;
    logic clk=0, rst=1, start=0;
    logic [7:0] data=0;
    wire tx, busy;
    integer n, k;
    always #(T/2) clk = ~clk;
    nexo8_uart_tx dut(.last(last), .clk(clk), .rst(rst), .start(start), .data(data), .tx(tx), .busy(busy));

    // Check each bit at every clock's falling edge, including exact duration.
    task automatic check_frame(input logic [7:0] value);
        logic [9:0] expected;
        begin
            expected = {1'b1,value,1'b0};
            @(negedge clk); data=value; start=1;
            @(posedge clk); #1;
            if (!busy || tx !== 0) $fatal(1,"start failed");
            @(negedge clk); start=0;
            for (k=0;k<10*DIV;k=k+1) begin
                if (tx !== expected[k/DIV] || !busy)
                    $fatal(1,"UART bit/duration mismatch at %0d value %h",k,value);
                @(negedge clk);
            end
            if (busy || tx !== 1) $fatal(1,"stop duration incorrect");
        end
    endtask
    initial begin
        repeat(2) @(negedge clk); #1 rst=0;
        for (n=0;n<256;n=n+1) check_frame(n[7:0]);
        DIV=8;
        for (n=0;n<256;n=n+1) check_frame(n[7:0]);
        DIV=104;
        // Reset aborts transmission and returns to idle high.
        @(negedge clk); data=8'h00; start=1;
        @(posedge clk); #1;
        @(negedge clk); start=0; rst=1;
        @(posedge clk); #1;
        if (busy || tx !== 1) $fatal(1,"UART did not reset");
        @(negedge clk); #1 rst=0;
        check_frame(8'h96);
        $display("PASS: all 256 UART bytes and exact 8N1 duration at 104 and 8 clocks per bit; reset/restart");
        $finish;
    end
    initial begin #4000000; $fatal(1,"UART timeout"); end
endmodule
