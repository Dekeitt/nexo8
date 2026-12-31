`timescale 1ns/1ps
// The routed netlist in step with the RTL of another bench, `BENCH: same inputs, and every
// output must be the same at every clock edge. +VCD=file writes down what each net does.
module tb_gates;
    wire [32:0] got;
    wire [32:0] want = {`BENCH.dut.sleeping, `BENCH.dut.irq_enabled, `BENCH.dut.irq_active,
        `BENCH.dut.bus_valid, `BENCH.dut.bus_write, `BENCH.dut.bus_addr, `BENCH.dut.bus_wdata,
        `BENCH.dut.halted, `BENCH.dut.faulted, `BENCH.dut.fault_code[1:0]};
    wire [2:0] fault_code;
    nexo8_gates gates(.clk(`BENCH.dut.clk), .rst(`BENCH.dut.rst), .event_pending(`BENCH.dut.event_pending),
        .bus_ready(`BENCH.dut.bus_ready), .bus_error(`BENCH.dut.bus_error), .bus_rdata(`BENCH.dut.bus_rdata),
        .sleeping(got[32]), .irq_enabled(got[31]), .irq_active(got[30]), .bus_valid(got[29]), .bus_write(got[28]),
        .bus_addr(got[27:12]), .bus_wdata(got[11:4]), .halted(got[3]), .faulted(got[2]), .fault_code(fault_code));
    assign got[1:0] = fault_code[1:0];
    integer edges = 0, limit;
    string vcd;
    always @(posedge `BENCH.dut.clk) if (!`BENCH.dut.rst) begin
        edges = edges + 1;
        if (got !== want || fault_code !== `BENCH.dut.fault_code) begin
            $display("MISMATCH at clock %0d: gates %b, RTL %b", edges, got, want); $fatal(1);
        end
        if (edges == limit) $finish;
    end
    final $display("STEPS %0d", edges);
    initial begin
        if (!$value$plusargs("STOP=%d", limit)) limit = 0;
        if ($value$plusargs("VCD=%s", vcd)) begin $dumpfile(vcd); #22 $dumpvars(2, tb_gates.gates); end
    end
endmodule
