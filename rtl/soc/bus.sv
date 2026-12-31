`timescale 1ns/1ps
// Nexo8 v0.1 memory map. Synchronous memory reads use one wait cycle;
// RAM writes and MMIO accept in one cycle when their target is ready.
module nexo8_soc_bus #(
    parameter ROM_FILE = "build/boot.hex",
    parameter USE_SPRAM = 0,
    parameter integer CLK_HZ = 12_000_000,
    parameter integer BAUD = 115_200
)(
    input logic clk, rst, uart_rx,
    input logic valid, wr,
    input logic [15:0] addr,
    input logic [7:0] wdata,
    output logic ready, error,
    output logic [7:0] rdata,
    output logic init_done,
    output wire uart_tx, uart_busy, event_pending
);
    localparam logic [15:0] UART_TX = 16'hff00, UART_STATUS = 16'hff01;
    typedef enum logic [1:0] {IDLE, ROM_RESPONSE, RAM_RESPONSE} state_t;
    state_t state;
    logic [11:0] clear_word;
    logic read_lane;
    logic rom_en, ram_en, tx_start, rx_pop, rx_clear, rx_flush, timer_capture;
    wire rx_available, framing, overrun;
    wire [7:0] rx_data, timer_low, timer_high;
    wire tick_due;
    logic timer_pending;
    logic [1:0] event_mask;
    logic mask_write, timer_ack;
    wire [1:0] event_status = {timer_pending, rx_available || framing || overrun};
    assign event_pending = |(event_status & event_mask);
    logic [11:0] ram_addr;
    logic [1:0] ram_we;
    logic [15:0] ram_d;
    wire [7:0] rom_q;
    wire [15:0] ram_q;
    wire select_rom = addr[15:13] == 3'b000;
    wire select_ram = addr[15:13] == 3'b001;

    nexo8_rom #(.ROM_FILE(ROM_FILE)) rom (
        .clk(clk), .en(rom_en), .addr(addr[12:0]), .q(rom_q));
    nexo8_ram #(.USE_SPRAM(USE_SPRAM)) ram (
        .clk(clk), .en(ram_en), .addr(ram_addr), .we(ram_we), .d(ram_d), .q(ram_q));
    nexo8_uart_tx #(.CLK_HZ(CLK_HZ), .BAUD(BAUD)) uart (
        .clk(clk), .rst(rst || !init_done), .start(tx_start),
        .data(wdata), .tx(uart_tx), .busy(uart_busy));

    nexo8_uart_rx #(.CLK_HZ(CLK_HZ), .BAUD(BAUD)) receiver (
        .clk(clk), .rst(rst || !init_done), .rx(uart_rx), .pop(rx_pop),
        .clear_errors(rx_clear), .flush(rx_flush), .available(rx_available),
        .data(rx_data), .framing(framing), .overrun(overrun));
    nexo8_timer #(.CLK_HZ(CLK_HZ)) timer (
        .clk(clk), .rst(rst || !init_done), .capture(timer_capture),
        .low(timer_low), .high(timer_high), .tick_due(tick_due));

    // Timer events coalesce; a fresh tick wins over simultaneous W1C. RX is
    // a level event cleared by consuming data/clearing UART errors.
    always_ff @(posedge clk) begin
        if (rst || !init_done) begin event_mask <= 0; timer_pending <= 0; end
        else begin
            if (mask_write) event_mask <= wdata[1:0];
            if (tick_due) timer_pending <= 1;
            else if (timer_ack) timer_pending <= 0;
        end
    end

    always_comb begin
        ready = 1'b0; error = 1'b0; rdata = 8'h00;
        rom_en = 1'b0; ram_en = 1'b0; ram_we = 2'b00;
        ram_addr = addr[12:1]; ram_d = {wdata, wdata};
        tx_start = 1'b0; rx_pop = 1'b0; rx_clear = 1'b0;
        rx_flush = 1'b0; timer_capture = 1'b0;
        mask_write = 1'b0; timer_ack = 1'b0;
        if (!rst) begin
            if (!init_done) begin
                // Clear exactly 4096 physical words in 4096 cycles.
                ram_en = 1'b1; ram_addr = clear_word;
                ram_we = 2'b11; ram_d = 16'h0000;
            end else if (valid) begin
                case (state)
                    ROM_RESPONSE: begin ready = 1'b1; rdata = rom_q; end
                    RAM_RESPONSE: begin
                        ready = 1'b1;
                        rdata = read_lane ? ram_q[15:8] : ram_q[7:0];
                    end
                    IDLE: begin
                        if (select_rom) begin
                            if (wr) begin ready = 1'b1; error = 1'b1; end
                            else rom_en = 1'b1;
                        end else if (select_ram) begin
                            ram_en = 1'b1;
                            if (wr) begin
                                ready = 1'b1;
                                ram_we = addr[0] ? 2'b10 : 2'b01;
                            end
                        end else if (addr == UART_TX && wr) begin
                            // Busy = backpressure, not a dropped byte.
                            ready = !uart_busy;
                            tx_start = !uart_busy;
                        end else if (addr == UART_STATUS && !wr) begin
                            ready = 1'b1;
                            rdata = {4'b0, overrun, framing, rx_available, !uart_busy};
                        end else if (addr == 16'hff02 && !wr) begin
                            ready = 1'b1; rdata = rx_data; rx_pop = 1'b1;
                        end else if (addr == 16'hff03 && wr) begin
                            ready = 1'b1; rx_clear = wdata[0]; rx_flush = wdata[1];
                        end else if (addr == 16'hff04 && !wr) begin
                            ready = 1'b1; rdata = timer_low; timer_capture = 1'b1;
                        end else if (addr == 16'hff05 && !wr) begin
                            ready = 1'b1; rdata = timer_high;
                        end else if (addr == 16'hff06) begin
                            ready = 1'b1; rdata = {6'b0,event_mask}; mask_write = wr;
                        end else if (addr == 16'hff07) begin
                            ready = 1'b1; rdata = {6'b0,event_status}; timer_ack = wr && wdata[1];
                        end else begin
                            ready = 1'b1; error = 1'b1;
                        end
                    end
                    default: begin ready = 1'b1; error = 1'b1; end
                endcase
            end
        end
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            init_done <= 1'b0; clear_word <= 12'h000;
            state <= IDLE; read_lane <= 1'b0;
        end else if (!init_done) begin
            state <= IDLE;
            if (clear_word == 12'hfff) init_done <= 1'b1;
            else clear_word <= clear_word + 12'd1;
        end else begin
            case (state)
                IDLE: if (valid && !wr) begin
                    if (select_rom) state <= ROM_RESPONSE;
                    else if (select_ram) begin
                        read_lane <= addr[0]; state <= RAM_RESPONSE;
                    end
                end
                ROM_RESPONSE, RAM_RESPONSE: if (valid && ready) state <= IDLE;
                default: state <= IDLE;
            endcase
        end
    end
endmodule
