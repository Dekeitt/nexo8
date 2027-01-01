`timescale 1ns/1ps
// The whole board with the test ROM: a computer at the serial pins sends one command
// after each prompt, a FRAM hangs from the Pmod and a monitor prints the last frame.
module tb_board_test #(parameter ROM_FILE = "build/boot.hex");
    localparam BIT = 109 * 40;    // the divider at 12.5625 MHz, on the clock used here
    logic clk = 0, rx = 1;
    always #20 clk = ~clk;    // the PLL model passes it on
    wire tx, red_n, green_n, cs_n, sck, mosi, miso, dvi_clk, hs, vs, de;
    wire [3:0] r, g, b;
    nexo8_icebreaker #(.ROM_FILE(ROM_FILE)) dut(
        .clk_12mhz(clk), .btn_n(1'b1), .uart_rx(rx), .uart_tx(tx), .led_r_n(red_n), .led_g_n(green_n),
        .fram_miso(miso), .fram_cs_n(cs_n), .fram_sck(sck), .fram_mosi(mosi),
        .dvi_r(r), .dvi_g(g), .dvi_b(b), .dvi_clk(dvi_clk), .dvi_hsync(hs), .dvi_vsync(vs), .dvi_de(de));
    tb_fram_model fram(.cs_n(cs_n), .sck(sck), .mosi(mosi), .miso(miso));

    logic [8:0] script [0:1023];  // bit 8: wait for a prompt before this byte
    string folder; integer n = 0, i, k, prompts = 0, taken = 0;
    logic [7:0] got, earlier = 0;
    initial forever begin
        @(negedge tx); #(BIT / 2);
        for (i = 0; i < 8; i = i + 1) begin #(BIT); got[i] = tx; end
        #(BIT); if (tx !== 1) $fatal(1, "stop bit");
        $display("T %h %0t", got, $time);
        if (earlier == ">" && got == " ") prompts = prompts + 1;
        earlier = got;
    end
    initial begin
        if (!$value$plusargs("DIR=%s", folder)) $fatal(1, "no +DIR");
        for (k = 0; k < 1024; k = k + 1) script[k] = 9'h1ff;
        $readmemh({folder, "/script.hex"}, script);
        while (script[n] !== 9'h1ff) begin
            if (script[n][8]) begin wait (prompts > taken); taken = prompts; end
            rx = 0; #(BIT);
            for (k = 0; k < 8; k = k + 1) begin rx = script[n][k]; #(BIT); end
            rx = 1; #(BIT); n = n + 1;
        end
    end
    always @(negedge red_n) begin $display("RED"); $finish; end
    initial begin #60000000; $fatal(1, "no light after 60 ms"); end
    logic frame = 0, old_vs = 1;
    always @(posedge dvi_clk) begin
        if (frame && de) $display("D %h", {r, g, b});
        if (old_vs && !vs) begin
            if (frame) begin
                for (k = 0; k < 32768; k = k + 1) if (fram.mem[k] !== 8'hff) $fatal(1, "the FRAM changed at %h", k);
                $display("FRAM %0d %0d", fram.reads, fram.writes); $finish;
            end
            if (!green_n) frame = 1;
        end
        old_vs = vs;
    end
endmodule
