`timescale 1ns/1ps
// The board top level seen from the video connector: a monitor samples the pins on
// the rising edge of dvi_clk, measures 640x480 timing and prints one whole frame.
module tb_gpu_board #(parameter ROM_FILE = "build/boot.hex");
    logic clk = 0;
    always #20 clk = ~clk;
    wire red_n, green_n, dvi_clk, hs, vs, de;
    wire [3:0] r, g, b;
    nexo8_icebreaker #(.ROM_FILE(ROM_FILE)) dut(
        .clk_12mhz(clk), .btn_n(1'b1), .uart_rx(1'b1), .uart_tx(), .led_r_n(red_n),
        .led_g_n(green_n), .fram_miso(1'b1), .fram_cs_n(), .fram_sck(), .fram_mosi(),
        .dvi_r(r), .dvi_g(g), .dvi_b(b), .dvi_clk(dvi_clk), .dvi_hsync(hs), .dvi_vsync(vs),
        .dvi_de(de));
    // Every video pin must be stable 9 ns before and after the sampling edge.
    wire [14:0] pins = {r, g, b, hs, vs, de};
    realtime changed = 0, sampled = -100;
    logic frame = 0, old_hs = 1, old_vs = 1;
    integer x = 0, lines = 0, clocks = 0, frame_clocks = 0, low = 0;
    always @(pins) begin
        changed = $realtime;
        if (frame && $realtime - sampled < 9) $fatal(1, "hold");
    end
    always @(posedge dvi_clk) begin
        sampled = $realtime;
        if (frame && sampled - changed < 9) $fatal(1, "setup");
        clocks = clocks + 1; frame_clocks = frame_clocks + 1;
        if (!hs) low = low + 1;
        if (old_hs && !hs) begin
            if (frame && clocks != 800) $fatal(1, "line of %0d clocks", clocks);
            clocks = 0; low = 1;
        end
        if (!old_hs && hs && frame && low != 96) $fatal(1, "hsync of %0d clocks", low);
        if (de && frame) begin $display("D %h", {r, g, b}); x = x + 1; end
        if (!de) begin
            if (x != 0) begin
                if (x != 640) $fatal(1, "line of %0d pixels", x);
                lines = lines + 1;
            end
            x = 0;
            if (frame && {r, g, b} != 0) $fatal(1, "colour while blanking");
        end
        if (old_vs && !vs) begin
            if (frame) begin
                if (frame_clocks != 420000 || lines != 480)
                    $fatal(1, "frame of %0d clocks, %0d lines", frame_clocks, lines);
                if (!red_n) $fatal(1, "CPU fault");
                $finish;
            end
            // The CPU has stopped: from here on the picture needs no processor.
            if (!green_n && dut.soc.gpu.frame_on) begin frame = 1; frame_clocks = 0; lines = 0; end
        end
        old_hs = hs; old_vs = vs;
    end
    initial begin #200000000; $fatal(1, "timeout"); end
endmodule
