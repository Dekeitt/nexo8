`timescale 1ns/1ps
module tb_soc #(
    parameter ROM_FILE = "build/boot.hex",
    parameter USE_SPRAM = 0
);
    // Scale wall-clock simulation time but retain exact clock/baud ratio.
    localparam integer T = 10, DIV = 104;
    logic clk = 0, rst = 1;
    always #(T/2) clk = ~clk;
    wire tx, busy, init_done, halted, faulted, retire;
    wire [2:0] fault_code;
    integer init_cycles = 0, cycles = 0, retired = 0, writes = 0, received = 0, stalls = 0;
    reg [7:0] serial_byte;
    integer j;
    nexo8_soc #(.ROM_FILE(ROM_FILE), .USE_SPRAM(USE_SPRAM)) dut(
        .clk(clk), .rst(rst), .uart_rx(1'b1), .uart_tx(tx), .uart_busy(busy), .init_done(init_done),
        .halted(halted), .faulted(faulted), .fault_code(fault_code),
        .retire_valid(retire)
    );

    initial begin
        repeat (2) @(negedge clk);
        #1 rst = 0;
    end

    // Receive from the physical single-bit TX pin, not the UART data register.
    initial begin
        wait(init_done === 1'b1);
        forever begin
            @(negedge tx);
            #(T*DIV/2);
            if (tx !== 0) $fatal(1,"bad UART start bit");
            for (j=0;j<8;j=j+1) begin
                #(T*DIV); serial_byte[j] = tx;
            end
            #(T*DIV);
            if (tx !== 1) $fatal(1,"bad UART stop bit");
            $display("RX %02h", serial_byte);
            received = received + 1;
        end
    end

    always @(posedge clk) begin
        if (!rst) begin
            if (!init_done) begin
                init_cycles = init_cycles + 1;
                if (dut.bus_valid !== 0)
                    $fatal(1,"CPU issued bus request during scrub");
            end else begin
                cycles = cycles + 1;
                if (dut.bus_valid && !dut.bus_ready) stalls = stalls + 1;
                if (dut.bus_valid && dut.bus_ready && dut.bus_write &&
                    dut.bus_addr == 16'hff00 && !dut.bus_error) begin
                    writes = writes + 1;
                    $display("TX %02h", dut.bus_wdata);
                end
                #1;
                if (retire) retired = retired + 1;
                if ((halted || faulted) && !busy) begin
                    if (received != writes) $fatal(1,"UART lost/duplicated a byte");
                    if (init_cycles != 4096) $fatal(1,"incorrect scrub duration");
                    $display("DONE %0d %0d %0d %0d %0d %0d %0d",
                        halted, fault_code, init_cycles, cycles, retired, stalls, received);
                    $finish;
                end
            end
        end
    end
    initial begin #(T*200000); $fatal(1,"SoC timeout"); end
endmodule
