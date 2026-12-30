`timescale 1ns/1ps
// Board wrapper, including configuration-time reset and manual user reset.
module tb_board #(parameter ROM_FILE = "build/boot.hex");
    logic clk=0, btn_n=1;
    wire tx, red_n, green_n;
    integer bytes=0;
    always #5 clk=~clk;
    nexo8_icebreaker #(.ROM_FILE(ROM_FILE)) dut(
        .clk_12mhz(clk),.btn_n(btn_n),.uart_rx(1'b1),.uart_tx(tx),.led_r_n(red_n),.led_g_n(green_n));
    always @(posedge clk)
        if (dut.soc.bus_valid && dut.soc.bus_ready && dut.soc.bus_write &&
            dut.soc.bus_addr==16'hff00 && !dut.soc.bus_error)
            bytes=bytes+1;
    initial begin
        // No external reset pulse: initialized reset_pipe must start the core.
        wait(green_n === 1'b0);
        #1;
        if (red_n !== 1 || tx !== 1 || bytes != 11)
            $fatal(1,"initial board boot failed");
        @(negedge clk); btn_n=0;
        repeat(8) @(negedge clk);
        if (green_n !== 1 || red_n !== 1)
            $fatal(1,"manual board reset failed");
        btn_n=1;
        wait(green_n === 1'b0);
        #1;
        if (red_n !== 1 || tx !== 1 || bytes != 22)
            $fatal(1,"second board boot failed");
        $display("PASS: board configuration reset, user button restart and LED status");
        $finish;
    end
    initial begin #1000000; $fatal(1,"board timeout"); end
endmodule
