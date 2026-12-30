`timescale 1ns/1ps
// UART TX, 8N1, no FIFO. Each start is accepted only when !busy.
module nexo8_uart_tx #(
    parameter integer CLK_HZ = 12_000_000,
    parameter integer BAUD = 115_200
)(
    input  logic clk, rst,
    input  logic start,
    input  logic [7:0] data,
    output logic tx, busy
);
    localparam integer DIV = (CLK_HZ + BAUD/2) / BAUD;
    localparam integer CW = (DIV > 1) ? $clog2(DIV) : 1;
    logic [CW-1:0] count;
    logic [3:0] bit_index;
    logic [9:0] shift;
    assign tx = busy ? shift[0] : 1'b1;

    always_ff @(posedge clk) begin
        if (rst) begin
            busy <= 1'b0; count <= '0; bit_index <= '0; shift <= 10'h3ff;
        end else if (!busy) begin
            if (start) begin
                shift <= {1'b1, data, 1'b0};
                busy <= 1'b1;
                count <= '0;
                bit_index <= '0;
            end
        end else if (count == DIV-1) begin
            count <= '0;
            if (bit_index == 4'd9) begin
                busy <= 1'b0;
            end else begin
                bit_index <= bit_index + 4'd1;
                shift <= {1'b1, shift[9:1]};
            end
        end else count <= count + 1'b1;
    end
endmodule
