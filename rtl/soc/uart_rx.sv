`timescale 1ns/1ps
// Asynchronous RX, 8N1, midpoint sampling and an elastic 16-byte FIFO.
// No flow control; drop newest on full and set sticky overrun.
// A bad stop bit discards the frame and sets sticky framing.
module nexo8_uart_rx #(
    parameter integer CLK_HZ = 12_000_000,
    parameter integer BAUD = 115_200
)(
    input logic clk, rst, rx, pop, clear_errors, flush,
    output wire available,
    output wire [7:0] data,
    output logic framing, overrun
);
    localparam integer DIV = (CLK_HZ + BAUD/2) / BAUD;
    localparam integer CW = (DIV > 1) ? $clog2(DIV) : 1;
    typedef enum logic [1:0] {IDLE, START, BITS, STOP} rxstate_t;
    rxstate_t state;
    (* async_reg = "true" *) logic sync1, sync2;
    logic [CW-1:0] count;
    logic [2:0] index;
    logic [7:0] shift;
    logic [7:0] fifo [0:15];
    logic [3:0] wptr, rptr;
    logic [4:0] used;
    wire accept_pop = pop && available;
    wire frame_end = state == STOP && count == 0;
    wire accept_push = frame_end && sync2 && ((used < 16) || accept_pop);
    assign available = used != 0;
    assign data = available ? fifo[rptr] : 8'h00;

    always_ff @(posedge clk) begin
        if (rst) begin
            sync1 <= 1; sync2 <= 1;
            state <= IDLE; count <= 0; index <= 0; shift <= 0;
            wptr <= 0; rptr <= 0; used <= 0;
            framing <= 0; overrun <= 0;
        end else begin
            sync1 <= rx; sync2 <= sync1;
            if (clear_errors) begin framing <= 0; overrun <= 0; end
            if (flush) begin
                wptr <= 0; rptr <= 0; used <= 0;
                state <= IDLE; count <= 0; index <= 0;
            end else begin
                if (accept_push) begin fifo[wptr] <= shift; wptr <= wptr + 1'b1; end
                if (accept_pop) rptr <= rptr + 1'b1;
                case ({accept_push,accept_pop})
                    2'b10: used <= used + 1'b1;
                    2'b01: used <= used - 1'b1;
                    default: begin end
                endcase
                if (frame_end && !sync2) framing <= 1;
                if (frame_end && sync2 && !accept_push) overrun <= 1;
                case (state)
                    IDLE: if (!sync2) begin state <= START; count <= DIV/2-1; end
                    START: if (count != 0) count <= count - 1'b1;
                        else if (sync2) state <= IDLE; // false start
                        else begin state <= BITS; count <= DIV-1; index <= 0; end
                    BITS: if (count != 0) count <= count - 1'b1;
                        else begin
                            shift[index] <= sync2; count <= DIV-1;
                            if (index == 7) state <= STOP;
                            else index <= index + 1'b1;
                        end
                    STOP: if (count != 0) count <= count - 1'b1;
                        else state <= IDLE;
                    default: state <= IDLE;
                endcase
            end
        end
    end
endmodule
