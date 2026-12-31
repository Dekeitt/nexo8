`timescale 1ns/1ps
// Reset while a store is backpressured, then reset from HALT.
module tb_reset;
    logic clk = 0, rst = 1, allow_write = 0;
    always #5 clk = ~clk;
    wire valid, wr, halted, faulted, retire, z, c;
    wire [15:0] addr, pc, sp, retire_pc;
    wire [7:0] wdata, a, x, retire_opcode;
    wire [2:0] fault_code;
    wire ready = valid && (!wr || allow_write);
    logic [7:0] rdata;
    integer committed = 0;
    always_comb begin
        case (addr)
            16'd0: rdata = 8'h10; // LDI ab
            16'd1: rdata = 8'hab;
            16'd2: rdata = 8'h12; // STA 2000
            16'd3: rdata = 8'h00;
            16'd4: rdata = 8'h20;
            16'd5: rdata = 8'h01; // HLT
            default: rdata = 8'hff;
        endcase
    end
    nexo8_cpu dut(.clk(clk), .rst(rst), .event_pending(1'b0), .bus_valid(valid), .bus_write(wr),
        .bus_addr(addr), .bus_wdata(wdata), .bus_ready(ready), .bus_error(1'b0),
        .bus_rdata(rdata), .halted(halted), .faulted(faulted), .fault_code(fault_code),
        .retire_valid(retire), .retire_pc(retire_pc), .retire_opcode(retire_opcode),
        .pc(pc), .sp(sp), .a(a), .x(x), .z(z), .c(c));

    always @(posedge clk)
        if (!rst && valid && wr && ready) begin
            if (addr != 16'h2000 || wdata != 8'hab) $fatal(1,"bad store");
            committed = committed + 1;
        end

    task automatic check_reset;
        begin
            if (a !== 0 || x !== 0 || sp !== 16'h4000 || pc !== 0 ||
                z !== 0 || c !== 0 || halted !== 0 || faulted !== 0 ||
                retire !== 0 || fault_code !== 0 || valid !== 0)
                $fatal(1,"incorrect reset state");
        end
    endtask
    initial begin
        repeat (2) @(posedge clk);
        #1; check_reset();
        @(negedge clk); rst = 0;
        wait (valid && wr);
        repeat (3) begin
            @(posedge clk); #1;
            if (!valid || !wr || addr !== 16'h2000 || wdata !== 8'hab)
                $fatal(1,"stalled store changed");
        end
        @(negedge clk); rst = 1;
        @(posedge clk); #1; check_reset();
        if (committed != 0) $fatal(1,"unaccepted store committed");
        @(negedge clk); allow_write = 1; rst = 0;
        wait (halted);
        #1;
        if (faulted || committed != 1 || a !== 8'hab || pc !== 16'h0006)
            $fatal(1,"restart failed");
        @(negedge clk); rst = 1;
        @(posedge clk); #1; check_reset();
        $display("PASS: reset cancels outstanding store and restarts HALT");
        $finish;
    end
    initial begin
        #10000; $fatal(1,"reset test timeout");
    end
endmodule
