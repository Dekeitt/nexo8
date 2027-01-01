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

    integer waited, seed=1, place, n, i, kind, earlier=0;
    reg [7:0] shadow [0:32767];
    // The CRC as its definition says, a bit at a time.
    reg [15:0] crc=16'hffff;
    task automatic crc_add(input [7:0] value);
        integer b;
        for(b=7;b>=0;b=b-1) crc={crc[14:0],1'b0}^(crc[15]^value[b] ? 16'h1021 : 16'h0);
    endtask
    task automatic crc_check;
        access(0,16'hff0b,0,crc[7:0],0); access(0,16'hff0c,0,crc[15:8],0);
    endtask
    // Long enough for a write on its way and for the end of a burst.
    task automatic quiet(input integer commands);
        repeat(600) @(negedge clk);
        repeat(300) begin @(negedge clk); if(!cs||sck) $fatal(1,"SPI idle toggling"); end
        if(media.partial!=0) $fatal(1,"byte cut short");
        if(media.reads+media.writes!=commands) $fatal(1,"%0d reads and %0d writes, not %0d",media.reads,media.writes,commands);
    endtask
    task automatic seek(input [14:0] to);
        access(1,16'hff08,to[7:0],0,0); access(1,16'hff09,{1'b0,to[14:8]},0,0);
    endtask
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
            waited=latency;
            if(write && address==16'hff0d) crc_add(value);
            if(address==16'hff0a) crc_add(write ? value : expected);
            if(write && address==16'hff0b) crc[7:0]=value;
            if(write && address==16'hff0c) crc[15:8]=value;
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
        crc_check;
        quiet(1); // two bytes across 7FFF, one command
        if(media.enables!=1 || media.bytes_written!=2) $fatal(1,"duplicate or missing WRITE/WREN");
        if(media.mem[32767]!==8'h52 || media.mem[0]!==8'h85) $fatal(1,"written to the wrong place");
        seek(15'h7fff);
        access(0,16'hff0a,0,8'h52,0);
        if(waited<62 || waited>72) $fatal(1,"first byte after %0d clocks",waited);
        repeat(40) @(negedge clk);
        access(0,16'hff0a,0,8'h85,0);
        if(waited!=0) $fatal(1,"second byte was not read ahead");
        access(0,16'hff0f,0,0,1);
        access(0,16'hff0d,0,0,1); // write only
        access(1,16'hff0f,0,0,1);
        access(0,16'hff0e,0,8'd103,0); access(1,16'hff0e,8'd7,0,0); access(0,16'hff0e,0,8'd7,0);
        quiet(2);
        // The byte at 1 was read ahead before the pause, and is still good after it.
        access(0,16'hff0a,0,8'hff,0);
        if(waited!=0) $fatal(1,"byte lost in the pause");
        access(0,16'hff0a,0,8'hff,0);
        quiet(3);
        // A write is accepted at once, makes the byte read ahead useless, and is read back.
        access(1,16'hff0a,8'h3c,0,0);
        if(waited>10) $fatal(1,"a write waited %0d clocks",waited);
        seek(15'd3);
        access(0,16'hff0a,0,8'h3c,0);
        quiet(5);
        for(i=0;i<32768;i=i+1) begin media.mem[i]=$urandom(seed); shadow[i]=media.mem[i]; end
        // Half of the address changes at each moment of the byte being read ahead, or written.
        for(n=0;n<200;n=n+1) for(kind=0;kind<4;kind=kind+1) begin
            seek(15'h1234); place=kind[0] ? 15'h4435 : 15'h1277;
            if(kind[1]) begin
                shadow[15'h1234]=n; access(1,16'hff0a,n,0,0);
            end else access(0,16'hff0a,0,shadow[15'h1234],0);
            repeat(n) @(negedge clk);
            access(1,kind[0] ? 16'hff09 : 16'hff08,kind[0] ? 8'h44 : 8'h77,0,0);
            access(0,16'hff0a,0,shadow[place],0);
        end
        // The next byte at each moment until well after the burst has closed by itself.
        for(n=0;n<320;n=n+1) for(kind=0;kind<2;kind=kind+1) begin
            seek(15'h2000);
            for(i=0;i<3;i=i+1) begin
                if(kind==1) begin
                    shadow[15'h2000+i]=$urandom(seed); access(1,16'hff0a,shadow[15'h2000+i],0,0);
                end else access(0,16'hff0a,0,shadow[15'h2000+i],0);
                repeat(n) @(negedge clk);
            end
        end
        // Any order of accesses, at any moment of the previous one. Around 7FFF and 0.
        place=4;
        seek(place);
        for(n=0;n<10000;n=n+1) begin
            kind=$urandom(seed)%16;
            if(kind==15) crc_check;
            else if(kind==14 && $urandom(seed)%4==0) access(1,16'hff0b+$urandom(seed)%3,$urandom(seed),0,0);
            else if(kind==0) begin place=(32764+$urandom(seed)%8)%32768; seek(place); end
            else if(kind==1) begin place=(place&32512)|($urandom(seed)%4); access(1,16'hff08,place[7:0],0,0); end
            else if(kind<4) repeat($urandom(seed)%(kind==2 ? 40 : 400)) @(negedge clk);
            else begin
                if(kind>9) repeat($urandom(seed)%8) @(negedge clk);
                if($urandom(seed)%8==0) earlier=!earlier;
                if(earlier) begin
                    shadow[place]=$urandom(seed); access(1,16'hff0a,shadow[place],0,0);
                end else access(0,16'hff0a,0,shadow[place],0);
                place=(place+1)%32768;
            end
        end
        repeat(600) @(negedge clk);
        quiet(media.reads+media.writes);
        for(i=0;i<32768;i=i+1) if(media.mem[i]!==shadow[i]) $fatal(1,"FRAM differs at %h",i);
        if(media.writes!=media.enables) $fatal(1,"WRITE without its WREN");
        // Reset during WREN, before a complete WRITE byte.
        seek(0); earlier=media.bytes_written;
        @(negedge clk); valid=1; wr=1; addr=16'hff0a; wdata=~shadow[0];
        @(negedge clk); valid=0;
        repeat(30) @(negedge clk);
        rst=1;
        repeat(3) @(negedge clk);
        if(!cs||sck) $fatal(1,"SPI reset failed");
        rst=0; wait(done);
        crc=16'hffff; crc_check;
        access(0,16'hff08,0,0,0);
        access(0,16'hff09,0,0,0);
        access(0,16'hff0a,0,shadow[0],0);
        if(media.bytes_written!=earlier) $fatal(1,"aborted transfer altered FRAM");
        $display("PASS SPI: one command per burst, 15-bit wrap, read-ahead, posted writes, 10000 random accesses, idle, reset (SPRAM=%0d)",USE_SPRAM);
        $finish;
    end
    initial begin #60000000; $fatal(1,"SPI test timeout"); end
endmodule
