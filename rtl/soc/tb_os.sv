`timescale 1ns/1ps
module tb_os #(
    parameter ROM_FILE="build/boot.hex", APP_FILE="build/app.hex", DISK_FILE="build/disk.hex",
    parameter USE_SPRAM=0, APP_LEN=28, COUNTER=0
);
    localparam DIV=104, T=10;
    logic clk=0,rst=1,rx=1;
    wire tx,busy,init_done,halted,faulted,retire_valid;
    wire [2:0] fault_code;
    wire cs,sck,mosi,miso;
    tb_fram_model media(.cs_n(cs),.sck(sck),.mosi(mosi),.miso(miso));
    logic [7:0] app [0:APP_LEN-1];
    logic [7:0] received,last_byte;
    logic [55:0] tail=0;
    integer job0_calls=0,job1_calls=0,job0_before,job1_before;
    integer rx_count=0,prompt_count=0,ready_count=0,cycles=0,retired=0;
    integer boot_cycles=0,boot_retired=0,i,old,old_prompt;
    integer idle_cycles=0,idle_sleep=0,idle_retired=0,idle_bus=0,wake_start=-1,wake_latency=-1;
    logic measuring=0,measure_wake=0;
    logic [15:0] minsp=16'h4000;
    always #(T/2) clk=~clk;
    nexo8_soc #(.ROM_FILE(ROM_FILE),.USE_SPRAM(USE_SPRAM)) dut(
        .clk(clk),.rst(rst),.uart_rx(rx),.uart_tx(tx),.uart_busy(busy),.init_done(init_done),
        .halted(halted),.faulted(faulted),.fault_code(fault_code),.retire_valid(retire_valid),
        .fram_cs_n(cs),.fram_sck(sck),.fram_mosi(mosi),.fram_miso(miso));
    // Text map of the screen, from either memory model.
    wire [15:0] map_word;
    integer map_index=0;
    generate
        if(USE_SPRAM) assign map_word=dut.gpu.vram.g_spram.ram.mem[map_index];
        else assign map_word=dut.gpu.vram.g_portable.mem[map_index];
    endgenerate
    logic [15:0] map [0:2047];
    always @(posedge clk) begin
        if(!rst) cycles=cycles+1;
        if(retire_valid) retired=retired+1;
        if(dut.bus_valid && dut.bus_ready && dut.bus_write) begin
            if(dut.bus_addr==16'h3e00+COUNTER) job0_calls=job0_calls+1;
            if(dut.bus_addr==16'h3d00+COUNTER) job1_calls=job1_calls+1;
        end
        if(init_done && dut.cpu.sp < minsp) minsp=dut.cpu.sp;
        if(faulted) $fatal(1,"OS fault %d",fault_code);
        if(dut.sleeping && dut.bus_valid) $fatal(1,"sleeping CPU drove bus");
        if(measuring) begin
            idle_cycles=idle_cycles+1;
            if(dut.sleeping) idle_sleep=idle_sleep+1;
            if(retire_valid) idle_retired=idle_retired+1;
            if(dut.bus_valid && dut.bus_ready) idle_bus=idle_bus+1;
        end
        if(measure_wake && wake_latency<0) begin
            if(wake_start<0 && dut.fabric.rx_available) wake_start=cycles;
            if(dut.bus_valid && dut.bus_ready && !dut.bus_write && dut.bus_addr==16'hff02) begin
                if(wake_start<0) $fatal(1,"RX pop before available");
                wake_latency=cycles-wake_start;
            end
        end
    end
    // Independently decode the external TX pin.
    initial forever begin
        @(negedge tx); #(DIV*T/2);
        if(tx!==0) $fatal(1,"TX start");
        for(integer b=0;b<8;b=b+1) begin #(DIV*T); received[b]=tx; end
        #(DIV*T); if(tx!==1) $fatal(1,"TX stop");
        last_byte=received; rx_count=rx_count+1;
        $display("RX %02h",received);
        tail={tail[47:0],received};
        if(tail[47:0]==48'h6e65786f3e20) begin
            prompt_count=prompt_count+1;
            if(prompt_count==1) begin boot_cycles=cycles; boot_retired=retired; end
        end
        if(tail==56'h52454144590d0a) ready_count=ready_count+1;
    end
    task automatic send_byte(input logic [7:0] value);
        integer j;
        begin
            @(negedge clk); rx=0; #(DIV*T);
            for(j=0;j<8;j=j+1) begin rx=value[j]; #(DIV*T); end
            rx=1; #(DIV*T);
        end
    endtask
    task automatic send_text(input string s);
        integer j;
        begin for(j=0;j<s.len();j=j+1) send_byte(s[j]); end
    endtask
    task automatic command(input string s, input logic lf);
        integer p;
        begin
            p=prompt_count; send_text(s); send_byte(13);
            if(lf) send_byte(10);
            wait(prompt_count>p);
        end
    endtask
    task automatic send_echo(input logic [7:0] value);
        integer n;
        begin
            n=rx_count; send_byte(value); wait(rx_count>n);
            if(last_byte!==value) $fatal(1,"loader echo expected=%h actual=%h",value,last_byte);
        end
    endtask
    initial begin
        $readmemh(APP_FILE,app); $readmemh(DISK_FILE,media.mem);
        repeat(5) @(negedge clk); rst=0;
        wait(prompt_count==1);
        repeat(256) @(negedge clk); // let prompt TX and firmware settle
        measuring=1; repeat(12000) @(negedge clk); measuring=0;
        measure_wake=1;
        command("run",0); command("help",0); command("info",1); command("mem",0); command("time",0);
        old_prompt=prompt_count; send_text("helx"); send_byte(8); send_text("p"); send_byte(13); wait(prompt_count>old_prompt);
        command("helpX",0);
        old_prompt=prompt_count; for(i=0;i<32;i=i+1) send_byte("x"); send_byte(13); wait(prompt_count>old_prompt);
        old=ready_count; old_prompt=prompt_count; send_text("load"); send_byte(13); wait(ready_count>old); send_byte(0); wait(prompt_count>old_prompt);
        old=ready_count; old_prompt=prompt_count; send_text("load"); send_byte(13); wait(ready_count>old);
        send_echo(APP_LEN); for(i=0;i<APP_LEN;i=i+1) send_echo(app[i]); wait(prompt_count>old_prompt);
        command("run",0);
        command("ls",0); command("save 0 persistent",0); command("add 0 text",0); command("store hello",0);
        command("cat 0",0); command("cat hello",0); command("ls",0);
        command("del 0",0); command("cat 0",0); command("run hello",0); command("ls",0);
        command("bg count",0); command("bg count",0); command("ps",0);
        job0_before=job0_calls; job1_before=job1_calls;
        repeat(36000) @(negedge clk);
        if(job0_calls-job0_before<2 || job1_calls-job1_before<2 ||
           (job0_calls-job0_before)-(job1_calls-job1_before)>1 ||
           (job1_calls-job1_before)-(job0_calls-job0_before)>1) $fatal(1,"scheduler missed timer/fairness");
        command("kill 1",0); command("kill 2",0); command("ps",0);
        job0_before=job0_calls; job1_before=job1_calls;
        repeat(12000) @(negedge clk);
        if(job0_calls!=job0_before || job1_calls!=job1_before) $fatal(1,"disabled scheduler woke");
        send_text("halt"); send_byte(13); wait(halted && !busy);
        #1;
        if(dut.cpu.sp!==16'h4000 || minsp<16'h3f00 || faulted) $fatal(1,"stack/fault invariant");
        wait(!dut.gpu.block_busy);
        for(i=0;i<2048;i=i+1) begin map_index=i; #1; map[i]=map_word; end
        $display("SCROLL %0d",dut.gpu.a_sy);
        for(i=0;i<2048;i=i+1) $display("V %h",map[i]);
        for(i=0;i<32768;i=i+1) $display("F %h",media.mem[i]);
        $display("DONE %0d %0d %0d %0d %0d %0d",boot_cycles,boot_retired,cycles,retired,16'h4000-minsp,rx_count);
        if(wake_latency<0) $fatal(1,"no wake latency observed");
        $display("IDLE %0d %0d %0d %0d %0d",idle_cycles,idle_sleep,idle_retired,idle_bus,wake_latency);
        $finish;
    end
    initial begin #60000000; $fatal(1,"OS timeout prompts=%d ready=%d",prompt_count,ready_count); end
endmodule
