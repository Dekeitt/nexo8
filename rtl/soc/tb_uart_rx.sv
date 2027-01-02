`timescale 1ns/1ps
module tb_uart_rx;
    localparam T=10;
    integer DIV=104;
    real bit_time=1040;          // of the sender
    wire [7:0] last=DIV-1;
    logic clk=0,rst=1,rx=1,pop=0,clear_errors=0,flush=0;
    wire available,framing,overrun;
    wire [7:0] data;
    integer i, speed, error;
    always #(T/2) clk=~clk;
    nexo8_uart_rx dut(.*);
    task automatic send_byte(input logic [7:0] value,input logic good_stop);
        integer j;
        begin
            rx=0; #(bit_time);
            for(j=0;j<8;j=j+1) begin rx=value[j]; #(bit_time); end
            rx=good_stop; #(bit_time*3/4); rx=1; #(bit_time/4);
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
        // Both speeds, with the clock of the sender 3 % slow and 3 % fast, and no pauses.
        for(speed=0;speed<2;speed=speed+1) for(error=-3;error<=3;error=error+1) begin
            DIV=speed ? 8 : 104; bit_time=DIV*T*(1+error/100.0);
            for(i=0;i<256;i=i+16) begin
                for(integer k=0;k<16;k=k+1) send_byte((i+k)*(speed ? 1 : 167),1);
                #(bit_time);
                for(integer k=0;k<16;k=k+1) take((i+k)*(speed ? 1 : 167));
            end
            if(available || framing || overrun) $fatal(1,"errors with the sender off by %0d%%",error);
        end
        DIV=104; bit_time=1040;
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
        $display("PASS: UART RX all 256 byte values, at 104 and 8 clocks per bit, sender off by up to 3%%, false start, framing, FIFO order, overflow, clear and flush");
        $finish;
    end
    initial begin #80000000; $fatal(1,"RX timeout"); end
endmodule
