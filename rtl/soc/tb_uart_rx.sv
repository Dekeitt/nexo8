`timescale 1ns/1ps
module tb_uart_rx;
    localparam DIV=104, T=10;
    logic clk=0,rst=1,rx=1,pop=0,clear_errors=0,flush=0;
    wire available,framing,overrun;
    wire [7:0] data;
    integer i;
    always #(T/2) clk=~clk;
    nexo8_uart_rx dut(.*);
    task automatic send_byte(input logic [7:0] value,input logic good_stop);
        integer j;
        begin
            @(negedge clk); rx=0; #(DIV*T);
            for(j=0;j<8;j=j+1) begin rx=value[j]; #(DIV*T); end
            rx=good_stop; #(DIV*T*3/4); rx=1; #(DIV*T/4);
        end
    endtask
    task automatic take(input logic [7:0] expected);
        begin
            @(negedge clk);
            if(!available || data!==expected) $fatal(1,"FIFO expected=%h got=%h available=%b",expected,data,available);
            pop=1; @(negedge clk); pop=0;
        end
    endtask
    initial begin
        repeat(5) @(negedge clk); rst=0;
        for(i=0;i<256;i=i+1) begin send_byte(i,1); take(i); end
        if(available || framing || overrun) $fatal(1,"byte sweep produced errors");
        // A short pulse is not a start bit.
        @(negedge clk); rx=0; #(DIV*T/4); rx=1; #(DIV*T*2);
        if(available || framing) $fatal(1,"false start accepted");
        send_byte(8'h5a,0); #(DIV*T*2);
        if(!framing || available) $fatal(1,"bad stop not discarded");
        for(i=0;i<17;i=i+1) send_byte(i+8'h80,1);
        if(!overrun || !framing) $fatal(1,"sticky errors not retained");
        for(i=0;i<16;i=i+1) take(i+8'h80);
        if(available) $fatal(1,"overflow FIFO contains extra data");
        clear_errors=1; @(negedge clk); clear_errors=0;
        if(framing || overrun) $fatal(1,"sticky clear failed");
        send_byte(8'h42,1); send_byte(8'h43,1);
        @(negedge clk); flush=1; @(negedge clk); flush=0;
        if(available || data!==0) $fatal(1,"flush failed");
        send_byte(8'h44,1); take(8'h44);
        $display("PASS: UART RX all 256 byte values, false start, framing, FIFO order, overflow, clear and flush");
        $finish;
    end
    initial begin #5000000; $fatal(1,"RX timeout"); end
endmodule
