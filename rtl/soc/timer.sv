`timescale 1ns/1ps
// 16-bit millisecond counter. Reading low captures the same value for high.
module nexo8_timer #(parameter integer CLK_HZ = 12_000_000)(
    input logic clk, rst, capture,
    output wire [7:0] low, high,
    output wire tick_due
);
    localparam integer DIV = CLK_HZ / 1000;
    localparam integer CW = (DIV > 1) ? $clog2(DIV) : 1;
    logic [CW-1:0] div_count;
    logic [15:0] ticks, snapshot;
    assign tick_due = div_count == DIV-1;
    assign low = ticks[7:0];
    assign high = snapshot[15:8];
    always_ff @(posedge clk) begin
        if (rst) begin div_count <= 0; ticks <= 0; snapshot <= 0; end
        else begin
            if (tick_due) begin div_count <= 0; ticks <= ticks + 1'b1; end
            else div_count <= div_count + 1'b1;
            if (capture) snapshot <= ticks;
        end
    end
endmodule
