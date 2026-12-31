`timescale 1ns/1ps
module tb_fram #(parameter ROM_FILE="build/boot.hex", USE_SPRAM=0);
    logic clk=0,rst=1,valid=0,wr=0;
    logic [15:0] addr=0;
    logic [7:0] wdata=0;
    wire ready,error,done,cs,sck,mosi,miso;
    wire [7:0] rdata;
    always #5 clk=~clk;
    nexo8_soc_bus #(.ROM_FILE(ROM_FILE),.USE_SPRAM(USE_SPRAM)) dut(
        .clk(clk),.rst(rst),.uart_rx(1'b1),.valid(valid),.wr(wr),
        .addr(addr),.wdata(wdata),.ready(ready),.error(error),.rdata(rdata),
        .init_done(done),.uart_tx(),.uart_busy(),.event_pending(),
        .fram_cs_n(cs),.fram_sck(sck),.fram_mosi(mosi),.fram_miso(miso));
    tb_fram_model media(.cs_n(cs),.sck(sck),.mosi(mosi),.miso(miso));

    task automatic access(input logic write, input [15:0] address,
                          input [7:0] value, input [7:0] expected,
                          input logic bad);
        integer latency;
        begin
            @(negedge clk); valid=1; wr=write; addr=address; wdata=value;
            latency=0;
            @(posedge clk);
            while(!ready) begin
                latency=latency+1;
                if(latency>600) $fatal(1,"timeout %h",address);
                @(posedge clk);
            end
            if(error!==bad || (!write && !bad && rdata!==expected))
                $fatal(1,"bad transfer %h: got %h expected %h, error %b",address,rdata,expected,error);
            if(address==16'hff0a && (latency<380 || !cs || sck))
                $fatal(1,"premature FRAM response");
            @(negedge clk); valid=0;
        end
    endtask
    initial begin
        repeat(3) @(negedge clk); rst=0;
        wait(done);
        access(1,16'hff08,8'hff,0,0);
        access(1,16'hff09,8'hff,0,0); // high bit masked
        access(0,16'hff09,0,8'h7f,0);
        access(1,16'hff0a,8'h52,0,0);
        access(1,16'hff0a,8'h85,0,0);
        access(0,16'hff08,0,1,0);
        access(0,16'hff09,0,0,0);
        if(media.writes!=2 || media.enables!=2) $fatal(1,"duplicate or missing WRITE/WREN");
        access(1,16'hff08,8'hff,0,0);
        access(1,16'hff09,8'h7f,0,0);
        access(0,16'hff0a,0,8'h52,0);
        access(0,16'hff0a,0,8'h85,0);
        access(0,16'hff0b,0,0,1);
        access(1,16'hff0b,0,0,1);
        if(media.reads!=2) $fatal(1,"duplicate or missing READ");
        repeat(30) begin @(negedge clk); if(!cs||sck) $fatal(1,"SPI idle toggling"); end
        // Reset during the WREN/WRITE sequence, before a complete WRITE byte.
        access(1,16'hff08,0,0,0);
        @(negedge clk); valid=1; wr=1; addr=16'hff0a; wdata=8'h33;
        repeat(30) @(negedge clk);
        rst=1; valid=0;
        repeat(3) @(negedge clk);
        if(!cs||sck) $fatal(1,"SPI reset failed");
        rst=0; wait(done);
        access(0,16'hff08,0,0,0);
        access(0,16'hff09,0,0,0);
        access(0,16'hff0a,0,8'h85,0);
        if(media.writes!=2) $fatal(1,"aborted transfer altered FRAM");
        $display("PASS SPI: exact WREN/WRITE/READ, 15-bit wrap, wait states, idle, reset persistence (SPRAM=%0d)",USE_SPRAM);
        $finish;
    end
    initial begin #2000000; $fatal(1,"SPI test timeout"); end
endmodule
