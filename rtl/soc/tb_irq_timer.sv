`timescale 1ns/1ps
module tb_irq_timer #(parameter ROM_FILE="build/irq.hex", USE_SPRAM=0);
    logic clk=0, rst=1;
    wire tx,busy,init_done,halted,faulted,retire;
    wire [2:0] fault_code;
    integer count=0,irq_count=0,wait_cycles=0,bus_ops=0,stack_ops=0;
    logic [7:0] result=0;
    nexo8_soc #(.ROM_FILE(ROM_FILE),.USE_SPRAM(USE_SPRAM),.CLK_HZ(1_000_000),.BAUD(9600)) dut(
        .clk(clk),.rst(rst),.uart_rx(1'b1),.uart_tx(tx),.uart_busy(busy),.init_done(init_done),
        .halted(halted),.faulted(faulted),.fault_code(fault_code),.retire_valid(retire));
    always #5 clk=~clk;
    always @(posedge clk) begin
        if(!rst && dut.sleeping) begin
            wait_cycles=wait_cycles+1;
            if(dut.bus_valid) $fatal(1,"bus not quiet while sleeping");
        end
        if(!rst && init_done && dut.bus_valid && dut.bus_ready) begin
            bus_ops=bus_ops+1;
            if(dut.bus_addr>=16'h3f00 && dut.bus_addr<16'h4000) stack_ops=stack_ops+1;
            if(dut.bus_write && dut.bus_addr==16'h2000) count=dut.bus_wdata;
            if(dut.bus_write && dut.bus_addr==16'h2001) result=dut.bus_wdata;
        end
        if(faulted) $fatal(1,"timer IRQ fault %d",fault_code);
    end
    always @(posedge dut.cpu.irq_active) if(!rst) irq_count=irq_count+1;
    initial begin
        repeat(4) @(negedge clk); rst=0;
        wait(halted); #1;
        if(result!==8'h5a || irq_count!=4 || count!=4 || stack_ops!=0 || dut.cpu.sp!==16'h4000 || wait_cycles<2500 || dut.event_pending)
            $fatal(1,"timer IRQ failed result=%h irq=%d count=%d stack=%d wait=%d",result,irq_count,count,stack_ops,wait_cycles);
        $display("PASS: timer IRQ/event loop SPRAM=%0d interrupts=%0d stack_transactions=%0d wait_cycles=%0d bus_ops=%0d",USE_SPRAM,irq_count,stack_ops,wait_cycles,bus_ops);
        $finish;
    end
    initial begin #500000; $fatal(1,"timer IRQ timeout"); end
endmodule
