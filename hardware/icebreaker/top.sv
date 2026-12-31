`timescale 1ns/1ps
// iCEBreaker iCE40UP5K-SG48, standard UART-to-FTDI routing.
// Configuration sets the reset synchronizer to asserted, then releases it.
module nexo8_icebreaker #(
    parameter ROM_FILE = "build/boot.hex"
)(
    input wire clk_12mhz, btn_n, uart_rx,
    output wire uart_tx, led_r_n, led_g_n,
    input wire fram_miso,
    output wire fram_cs_n, fram_sck, fram_mosi
);
    // Route the only real clock on a dedicated global buffer. Other nets
    // use normal fabric routing; nextpnr automatic promotion is disabled.
    wire clk_global;
    SB_GB clock_buffer(.USER_SIGNAL_TO_GLOBAL_BUFFER(clk_12mhz), .GLOBAL_BUFFER_OUTPUT(clk_global));
    (* async_reg = "true" *) logic [2:0] reset_pipe = 3'b111;
    always_ff @(posedge clk_global)
        reset_pipe <= {reset_pipe[1:0], !btn_n};

    wire uart_busy, halted, faulted;
    nexo8_soc #(.ROM_FILE(ROM_FILE), .USE_SPRAM(1), .CLK_HZ(12_000_000), .BAUD(115_200)) soc (
        .clk(clk_global), .rst(reset_pipe[2]), .uart_rx(uart_rx),
        .uart_tx(uart_tx), .uart_busy(uart_busy), .init_done(),
        .halted(halted), .faulted(faulted), .fault_code(), .retire_valid(),
        .fram_miso(fram_miso), .fram_cs_n(fram_cs_n), .fram_sck(fram_sck), .fram_mosi(fram_mosi)
    );
    assign led_r_n = !faulted;
    assign led_g_n = !(halted && !uart_busy);
endmodule
