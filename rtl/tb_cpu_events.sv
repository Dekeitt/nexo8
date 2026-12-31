`timescale 1ns/1ps
// Directed asynchronous event timing, stalled CALL, shadow restore and reset.
module tb_cpu_events #(parameter ROM_FILE="build/irq.hex");
    logic clk=0,rst=1,event_pending=0,hold=0;
    wire valid,wr,halted,faulted,retire,z,c,sleeping,irq_enabled,irq_active;
    wire [2:0] fault_code;
    wire [15:0] addr,pc,sp,retire_pc;
    wire [7:0] wdata,a,x,retire_opcode;
    wire ready=valid && !hold;
    logic [7:0] rom [0:8191];
    logic [7:0] ram [0:8191];
    wire [7:0] rdata= addr<16'h2000 ? rom[addr] : ram[addr-16'h2000];
    wire err=addr>=16'h4000 || (wr && addr<16'h2000);
    integer writes=0,irqs=0,cycles=0;
    logic [15:0] call_pc;
    nexo8_cpu dut(.clk(clk),.rst(rst),.event_pending(event_pending),.sleeping(sleeping),
        .irq_enabled(irq_enabled),.irq_active(irq_active),.bus_valid(valid),.bus_write(wr),
        .bus_addr(addr),.bus_wdata(wdata),.bus_ready(ready),.bus_error(err),.bus_rdata(rdata),
        .halted(halted),.faulted(faulted),.fault_code(fault_code),.retire_valid(retire),
        .retire_pc(retire_pc),.retire_opcode(retire_opcode),.pc(pc),.sp(sp),.a(a),.x(x),.z(z),.c(c));
    always #5 clk=~clk;
    always @(posedge clk) begin
        cycles=cycles+1;
        if(!rst && valid && wr && ready && !err) begin ram[addr-16'h2000]<=wdata; writes=writes+1; end
        if(!rst && sleeping && valid) $fatal(1,"bus active in WFE");
        if(!rst && faulted) $fatal(1,"CPU fault %d",fault_code);
        #1;
        if(retire && retire_opcode==8'h35) call_pc=pc;
    end
    always @(posedge irq_active) if(!rst) irqs=irqs+1;
    initial begin
        $readmemh(ROM_FILE,rom);
        for(integer i=0;i<8192;i=i+1) ram[i]=0;
        repeat(3) @(negedge clk); rst=0;
        wait(sleeping); @(negedge clk);
        repeat(32) begin
            @(negedge clk); if(valid || retire || halted || irq_active || irq_enabled) $fatal(1,"WFE not quiescent");
        end
        // Reset a sleeping CPU; reset IE/context/PC and permit a clean restart.
        rst=1; @(negedge clk);
        if(sleeping || irq_enabled || irq_active || pc!==0 || sp!==16'h4000) $fatal(1,"reset from WFE");
        rst=0; wait(sleeping); @(negedge clk); event_pending=1;
        @(negedge clk); if(sleeping || irq_active) $fatal(1,"DI WFE did not wake without IRQ");
        event_pending=0;
        // Assert while a CALL write is backpressured. The accepted first/second
        // stack writes cannot be abandoned; interrupt sees post-CALL PC/SP.
        wait(valid && wr && addr==16'h3fff); @(negedge clk); hold=1; event_pending=1;
        repeat(7) begin
            @(negedge clk);
            if(!valid || !wr || addr!==16'h3fff || irq_active || sp!==16'h4000) $fatal(1,"IRQ interrupted stalled transfer");
        end
        hold=0;
        wait(irq_active); @(negedge clk);
        if(pc!==16'h000f || sp!==16'h3ffe || irq_enabled || irqs!=1) $fatal(1,"entry is not precise");
        wait(retire && retire_opcode==8'h03); @(negedge clk);
        if(!irq_active || irq_enabled || irqs!=1) $fatal(1,"nested EI enabled interrupts");
        event_pending=0;
        wait(retire && retire_opcode==8'h05); @(negedge clk);
        if(irq_active || !irq_enabled || pc!==call_pc || sp!==16'h3ffe || a!==8'h55 || x!==8'h22 || z!==0 || c!==1)
            $fatal(1,"shadow context incorrect pc=%h sp=%h A=%h X=%h Z=%b C=%b",pc,sp,a,x,z,c);
        wait(retire && retire_opcode==8'h04); @(negedge clk); event_pending=1;
        wait(halted); @(negedge clk);
        if(a!==8'h56 || x!==8'h22 || sp!==16'h4000 || ram[0]!==8'h55 || ram[1]!==8'ha5 || writes!=4 || irqs!=1 || irq_enabled)
            $fatal(1,"final state or side-effect count mismatch");
        repeat(32) begin @(negedge clk); if(valid || retire || !halted || irq_active) $fatal(1,"event woke HLT"); end
        $display("PASS: WFE reset/quiescence, pending wake with IE=0, precise IRQ during stalled CALL, no nesting, shadow restore, IRET, HLT sticky");
        $finish;
    end
    initial begin #200000; $fatal(1,"CPU event timeout"); end
endmodule
