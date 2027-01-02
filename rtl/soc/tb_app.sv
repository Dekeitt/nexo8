`timescale 1ns/1ps
// An application sent through the serial pin as tools/upload_app.py does, stored in the
// FRAM, run by its name after a reset, and played. A frame ends every time the CPU has slept
// for a while: the real one would take 210,000 clocks. Prints the final screen.
module tb_app #(
    parameter ROM_FILE="", APP_FILE="", KEYS_FILE="", parameter USE_SPRAM=0, APP_LEN=1, FRAMES=1
);
    integer DIV=104; // clocks per bit, until `fast`
    logic clk=0, rst=1, rx=1;
    always #5 clk=~clk;
    wire tx, busy, halted, faulted, sck, cs, mosi, miso;
    nexo8_soc #(.ROM_FILE(ROM_FILE), .USE_SPRAM(USE_SPRAM)) dut(
        .clk(clk), .rst(rst), .uart_rx(rx), .uart_tx(tx), .uart_busy(busy), .init_done(),
        .halted(halted), .faulted(faulted), .fault_code(), .retire_valid(),
        .fram_cs_n(cs), .fram_sck(sck), .fram_mosi(mosi), .fram_miso(miso));
    tb_fram_model media(.cs_n(cs), .sck(sck), .mosi(mosi), .miso(miso));

    logic [7:0] app [0:APP_LEN+1], keys [0:FRAMES-1], received, last_byte;
    logic [47:0] tail=0;
    integer echoed=0, cycles=0, asleep=0, awake=0, i, since, step_cycles=0, worst=0, second=0;
    always @(posedge clk) begin
        cycles<=cycles+1;
        asleep<=dut.sleeping ? asleep+1 : 0;
        if(!dut.sleeping) awake<=awake+1;
        if(faulted) $fatal(1,"CPU fault");
        if(dut.sleeping && dut.bus_valid) $fatal(1,"sleeping CPU drove the bus");
    end
    initial forever begin
        @(negedge tx); #(DIV*5);
        for(integer b=0;b<8;b=b+1) begin #(DIV*10); received[b]=tx; end
        #(DIV*10); if(tx!==1) $fatal(1,"TX stop");
        last_byte=received; tail={tail[39:0],received}; echoed=echoed+1;
    end
    task automatic send(input logic [7:0] value, input logic echo);
        integer n;
        begin
            n=echoed;
            @(negedge clk); rx=0; #(DIV*10);
            for(integer j=0;j<8;j=j+1) begin rx=value[j]; #(DIV*10); end
            rx=1; #(DIV*10);
            if(echo) begin
                wait(echoed>n);
                if(last_byte!==value) $fatal(1,"echo of %h was %h",value,last_byte);
            end
        end
    endtask
    task automatic speed(input integer div);
        begin send(13,0); wait(tail[31:0]==32'h4f4b0d0a); DIV=div; repeat(3000) @(negedge clk); tail=0; send(13,0); prompt; end
    endtask
    task automatic text(input string s);
        for(integer j=0;j<s.len();j=j+1) send(s[j],1);
    endtask
    task automatic at_once(input string s); // as the uploader does: the FIFO must be enough
        for(integer j=0;j<s.len();j=j+1) send(s[j],0);
    endtask
    task automatic prompt;
        begin wait(tail==48'h6e65786f3e20); repeat(200) @(negedge clk); end
    endtask
    task automatic settle; // until it has slept for longer than any pause in its work
        begin repeat(2) @(negedge clk); wait(asleep>40); @(negedge clk); end
    endtask
    // The real vertical blank never arrives; this bench supplies it.
    initial force dut.gpu.next_v = 10'd0;

    // Palette, map, glyphs and sprites: what the emulator must also have.
    wire [15:0] word;
    integer at=0;
    generate
        if(USE_SPRAM) assign word=dut.gpu.vram.g_spram.ram.mem[at];
        else assign word=dut.gpu.vram.g_portable.mem[at];
    endgenerate
    initial begin
        $readmemh(APP_FILE,app); $readmemh(KEYS_FILE,keys);
        repeat(5) @(negedge clk); rst=0;
        prompt; text("fast"); speed(8);
        text("loadc"); send(13,0); wait(tail[39:0]==40'h4144590d0a); // READY
        since=cycles;
        send(APP_LEN%256,0); send(APP_LEN/256,0);
        for(i=0;i<APP_LEN+2;i=i+1) send(app[i],0);
        prompt;
        $display("LOAD %0d",cycles-since);
        at_once("store app"); send(13,0); since=cycles;
        prompt; $display("STORE %0d",cycles-since);
        text("slow"); speed(104);
        rst=1; tail=0; repeat(5) @(negedge clk); rst=0;
        prompt; text("run app"); send(13,0); since=cycles;
        wait(dut.cpu.pc==16'h2100); $display("RUN %0d",cycles-since);
        settle;
        for(i=0;i<FRAMES;i=i+1) begin
            if(keys[i]!=0) begin send(keys[i],0); settle; end
            since=awake;
            @(negedge clk) dut.gpu.events[0]=1; // sticky until acknowledged
            settle;
            step_cycles=awake-since;
            if(step_cycles>worst) begin second=worst; worst=step_cycles; end
            else if(step_cycles>second) second=step_cycles;
        end
        wait(!dut.gpu.block_busy); repeat(4) @(negedge clk);
        for(i=0;i<16384;i=i+1) begin at=i; #1; $display("V %h",word); end
        for(i=0;i<32;i=i+1) $display("P %h",dut.gpu.palette[i]);
        for(i=0;i<32768;i=i+1) $display("F %h",media.mem[i]);
        $display("DONE %0d %0d %0d",cycles,worst,second);
        $finish;
    end
    initial begin #400_000_000; $fatal(1,"timeout"); end
endmodule
