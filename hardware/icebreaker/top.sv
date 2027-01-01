`timescale 1ns/1ps
// iCEBreaker iCE40UP5K-SG48: FTDI serial port, 12-bit DVI Pmod on P1A+P1B, optional
// SPI FRAM on P2. Configuration sets the reset synchronizer, then releases it once
// the PLL is stable.
module nexo8_icebreaker #(
    parameter ROM_FILE = "build/boot.hex",
    parameter PLL = 66    // see below; more is faster, to look for the limit of a board
)(
    input wire clk_12mhz, btn_n, uart_rx,
    output wire uart_tx, led_r_n, led_g_n,
    input wire fram_miso,
    output wire fram_cs_n, fram_sck, fram_mosi,
    output wire [3:0] dvi_r, dvi_g, dvi_b,
    output wire dvi_clk, dvi_hsync, dvi_vsync, dvi_de
);
    // 12 MHz x 67 / 32 = 25.125 MHz, the pixel clock, and exactly half of it for the
    // whole SoC. Only the clock pin of the video connector uses the fast one. With another
    // PLL value, 45 to 87, the machine runs at 12 MHz x (PLL + 1) / 64 and few monitors follow.
    wire clk_pixel, clk, locked;
    SB_PLL40_2F_PAD #(
        .FEEDBACK_PATH("SIMPLE"), .DIVR(4'd0), .DIVF(PLL[6:0]), .DIVQ(3'd5), .FILTER_RANGE(3'd1),
        .PLLOUT_SELECT_PORTA("GENCLK"), .PLLOUT_SELECT_PORTB("GENCLK_HALF")
    ) pll (
        .PACKAGEPIN(clk_12mhz), .PLLOUTGLOBALA(clk_pixel), .PLLOUTGLOBALB(clk),
        .LOCK(locked), .RESETB(1'b1), .BYPASS(1'b0)
    );
    (* async_reg = "true" *) logic [2:0] reset_pipe = 3'b111;
    always_ff @(posedge clk)
        reset_pipe <= {reset_pipe[1:0], !btn_n || !locked};

    wire uart_busy, halted, faulted, hsync, vsync, active;
    wire [3:0] red, green, blue;
    nexo8_soc #(.ROM_FILE(ROM_FILE), .USE_SPRAM(1), .CLK_HZ(12_000_000 / 64 * (PLL + 1)), .BAUD(115_200)) soc (
        .clk(clk), .rst(reset_pipe[2]), .uart_rx(uart_rx),
        .uart_tx(uart_tx), .uart_busy(uart_busy), .init_done(),
        .halted(halted), .faulted(faulted), .fault_code(), .retire_valid(),
        .fram_miso(fram_miso), .fram_cs_n(fram_cs_n), .fram_sck(fram_sck), .fram_mosi(fram_mosi),
        .red(red), .green(green), .blue(blue), .hsync(hsync), .vsync(vsync), .active(active)
    );
    assign led_r_n = !faulted;
    assign led_g_n = !(halted && !uart_busy);

    // Video leaves from the pin registers, so signals change together, every two pixel
    // clocks. The clock pin is inverted: it rises 20 ns after a change.
    SB_IO #(.PIN_TYPE(6'b0101_01)) video [13:0] (
        .PACKAGE_PIN({dvi_r, dvi_g, dvi_b[3], dvi_b[1:0], dvi_hsync, dvi_vsync, dvi_de}),
        .OUTPUT_CLK(clk), .D_OUT_0({red, green, blue[3], blue[1:0], hsync, vsync, active}));
    // This pin shares its cell, and so its output clock, with dvi_clk.
    logic blue_2;
    always_ff @(posedge clk) blue_2 <= blue[2];
    assign dvi_b[2] = blue_2;
    SB_IO #(.PIN_TYPE(6'b0100_01)) video_clock (
        .PACKAGE_PIN(dvi_clk), .OUTPUT_CLK(clk_pixel), .D_OUT_0(1'b0), .D_OUT_1(1'b1));
endmodule
