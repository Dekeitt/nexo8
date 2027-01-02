`timescale 1ns/1ps
// Nexo8 memory map. Synchronous memory needs one wait cycle, except when the byte
// is already at its output. ROM: accepting byte n starts reading n+1. RAM: a read
// brings a 16-bit word, and accepting its odd byte starts reading the next one.
// So sequential reads do not wait. RAM writes and ready MMIO take one cycle.
//
// Only ROM and RAM are read ahead. I/O registers react to the accepted request
// alone, so speculation cannot pop the receiver or capture the timer. Each memory remembers its own address: data
// accesses to RAM do not disturb the instruction stream from ROM.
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
    output wire uart_tx, uart_busy, event_pending,
    input wire fram_miso,
    output wire fram_cs_n, fram_sck, fram_mosi,
    // Nexo2D answers 4000-BFFF and FE00-FEFF. Its block mover reads RAM words in the
    // cycles that the CPU leaves free, and gets the data one cycle after the grant.
    output wire gpu_valid,
    input wire gpu_ready, gpu_error,
    input wire [7:0] gpu_rdata,
    input wire dma_req,
    input wire [11:0] dma_addr,
    output logic dma_grant,
    output wire [15:0] dma_q
);
    localparam logic [15:0] UART_TX = 16'hff00, UART_STATUS = 16'hff01;
    logic [11:0] clear_word;
    // Address of the byte or word now at each memory's output, if any.
    logic [12:0] rom_held, rom_addr;
    logic [11:0] ram_held;
    logic rom_valid, ram_valid;
    logic rom_en, ram_en, tx_start, rx_pop, rx_clear, rx_flush, timer_capture;
    wire rx_available, framing, overrun;
    wire [7:0] rx_data, timer_low, timer_high;
    logic [7:0] io_data;
    logic [14:0] fram_address;
    wire fram_request = !rst && init_done && valid && addr == 16'hff0a;
    wire fram_ready;
    wire [7:0] fram_data;
    wire fram_seek = valid && wr && (addr == 16'hff08 || addr == 16'hff09);
    nexo8_fram storage (
        .clk(clk), .rst(rst || !init_done), .request(fram_request), .seek(fram_seek),
        .wr(wr), .address(fram_address), .wdata(wdata), .ready(fram_ready),
        .rdata(fram_data), .miso(fram_miso), .cs_n(fram_cs_n),
        .sck(fram_sck), .mosi(fram_mosi));
    // CRC-16/CCITT-FALSE of the bytes read and written at FF0A, and written at FF0D.
    logic [15:0] fram_crc;
    wire [7:0] crc_first = fram_crc[15:8] ^ (wr ? wdata : fram_data);
    wire [7:0] crc_byte = crc_first ^ (crc_first >> 4);
    always_ff @(posedge clk) begin
        if (rst || !init_done) begin
            fram_address <= 0; fram_crc <= 16'hffff;
        end else if (valid && ready && !error) begin
            if (addr == 16'hff0a) fram_address <= fram_address + 15'd1;
            if (addr == 16'hff0a || addr == 16'hff0d) begin
                fram_crc <= {fram_crc[7:0],8'b0} ^ {crc_byte[3:0],12'b0} ^ {3'b0,crc_byte,5'b0} ^ {8'b0,crc_byte};
            end
            else if (wr && addr == 16'hff0b) fram_crc[7:0] <= wdata;
            else if (wr && addr == 16'hff0c) fram_crc[15:8] <= wdata;
            else if (wr && addr == 16'hff08) fram_address[7:0] <= wdata;
            else if (wr && addr == 16'hff09) fram_address[14:8] <= wdata[6:0];
        end
    end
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
    wire select_gpu = (addr[15] ^ addr[14]) || addr[15:8] == 8'hfe;
    assign gpu_valid = valid && init_done && select_gpu;
    assign dma_q = ram_q;
    wire rom_hit = rom_valid && rom_held == addr[12:0];
    wire ram_hit = ram_valid && ram_held == addr[12:1];

    nexo8_rom #(.ROM_FILE(ROM_FILE)) rom (
        .clk(clk), .en(rom_en), .addr(rom_addr), .q(rom_q));
    nexo8_ram #(.USE_SPRAM(USE_SPRAM)) ram (
        .clk(clk), .en(ram_en), .addr(ram_addr), .we(ram_we), .d(ram_d), .q(ram_q));
    // Clocks per bit of the serial port, less one. Programs may change it.
    localparam integer UART_DIV = (CLK_HZ + BAUD/2) / BAUD;
    initial if (UART_DIV > 256) $fatal(1, "BAUD is too low for this clock");
    logic [7:0] uart_last;
    always_ff @(posedge clk) begin
        if (rst || !init_done) uart_last <= 8'(UART_DIV-1);
        else if (valid && ready && wr && addr == 16'hff0e) uart_last <= wdata;
    end
    nexo8_uart_tx uart (
        .last(uart_last), .clk(clk), .rst(rst || !init_done), .start(tx_start),
        .data(wdata), .tx(uart_tx), .busy(uart_busy));

    nexo8_uart_rx receiver (
        .last(uart_last), .clk(clk), .rst(rst || !init_done), .rx(uart_rx), .pop(rx_pop),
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
        ready = 1'b0; error = 1'b0;
        rom_en = 1'b0; ram_en = 1'b0; ram_we = 2'b00;
        rom_addr = rom_hit ? rom_held + 13'd1 : addr[12:0];
        ram_addr = (ram_hit && !wr) ? ram_held + 12'd1 : addr[12:1];
        ram_d = {wdata, wdata};
        tx_start = 1'b0; rx_pop = 1'b0; rx_clear = 1'b0;
        rx_flush = 1'b0; timer_capture = 1'b0;
        mask_write = 1'b0; timer_ack = 1'b0;
        dma_grant = 1'b0;
        if (!rst) begin
            if (!init_done) begin
                // Clear exactly 4096 physical words in 4096 cycles.
                ram_en = 1'b1; ram_addr = clear_word;
                ram_we = 2'b11; ram_d = 16'h0000;
            end else if (valid) begin
                if (select_rom) begin
                    ready = wr || rom_hit;
                    error = wr;
                    rom_en = !wr;
                end else if (select_ram) begin
                    ready = wr || ram_hit;
                    // The other byte of the word needs no new access.
                    ram_en = wr || !ram_hit || addr[0];
                    if (wr) ram_we = addr[0] ? 2'b10 : 2'b01;
                end else if (select_gpu) begin
                    ready = gpu_ready;
                    error = gpu_error;
                end else if (addr == 16'hff0a) begin
                    ready = fram_ready;
                end else if (addr == UART_TX && wr) begin
                    // Busy = backpressure, not a dropped byte.
                    ready = !uart_busy;
                    tx_start = !uart_busy;
                end else begin
                    ready = 1'b1;
                    if (wr) begin
                        error = !(addr == 16'hff03 || addr == 16'hff06 ||
                                  addr == 16'hff07 || addr == 16'hff08 || addr == 16'hff09 ||
                                  addr == 16'hff0b || addr == 16'hff0c ||
                                  addr == 16'hff0d || addr == 16'hff0e);
                        rx_clear = addr == 16'hff03 && wdata[0];
                        rx_flush = addr == 16'hff03 && wdata[1];
                        mask_write = addr == 16'hff06;
                        timer_ack = addr == 16'hff07 && wdata[1];
                    end else begin
                        error = !(addr == UART_STATUS || addr == 16'hff02 ||
                                  addr == 16'hff04 || addr == 16'hff05 ||
                                  addr == 16'hff06 || addr == 16'hff07 || addr == 16'hff08 || addr == 16'hff09 ||
                                  addr == 16'hff0b || addr == 16'hff0c || addr == 16'hff0e);
                        rx_pop = addr == 16'hff02;
                        timer_capture = addr == 16'hff04;
                    end
                end
            end
            if (init_done && !ram_en && dma_req) begin
                dma_grant = 1'b1;
                ram_en = 1'b1; ram_addr = dma_addr;
            end
        end
    end
    // Independent of ready and error, to keep the data path short.
    assign rdata = select_rom ? rom_q
                 : select_ram ? (addr[0] ? ram_q[15:8] : ram_q[7:0])
                 : select_gpu ? gpu_rdata
                 : io_data;
    always_comb case (addr[3:0])
        4'd1: io_data = {4'b0, overrun, framing, rx_available, !uart_busy};
        4'd2: io_data = rx_data;
        4'd4: io_data = timer_low;
        4'd5: io_data = timer_high;
        4'd6: io_data = {6'b0, event_mask};
        4'd7: io_data = {6'b0, event_status};
        4'd8: io_data = fram_address[7:0];
        4'd9: io_data = {1'b0, fram_address[14:8]};
        4'd10: io_data = fram_data;
        4'd11: io_data = fram_crc[7:0];
        4'd12: io_data = fram_crc[15:8];
        4'd14: io_data = uart_last;
        default: io_data = 8'h00;
    endcase

    always_ff @(posedge clk) begin
        if (rst) begin
            init_done <= 1'b0; clear_word <= 12'h000;
            rom_valid <= 1'b0; ram_valid <= 1'b0;
        end else if (!init_done) begin
            if (clear_word == 12'hfff) init_done <= 1'b1;
            else clear_word <= clear_word + 12'd1;
        end else begin
            if (rom_en) begin rom_held <= rom_addr; rom_valid <= 1'b1; end
            // The RAM has one port: a write leaves its output undefined, and a word
            // read for the block mover replaces the one the CPU had.
            if (ram_en) begin ram_held <= ram_addr; ram_valid <= ram_we == 2'b00; end
        end
    end
endmodule

// SPI FRAM master, mode 0/MSB first, 15-bit address. One command serves every byte at
// consecutive addresses: after a read the next byte is fetched ahead, and a write is
// accepted at once and sent while the CPU goes on. Any other access ends the burst, and so
// does a pause, so CS is high and SCK still whenever the memory is not in use.
// Each write burst is WREN (a separate CS pulse), then WRITE/address/data.
// At 12.56 MHz and HALF_PERIOD=1: SCK=6.3 MHz, of the 25 that the FM25V02A takes.
module nexo8_fram #(parameter integer HALF_PERIOD=1, PAUSE_BITS=8)(
    input wire clk, rst, request, wr,
    input wire seek,             // the address is changing
    input wire [14:0] address,   // advances when a request is accepted
    input wire [7:0] wdata,
    output wire ready,
    output logic [7:0] rdata,
    input wire miso,
    output logic cs_n, sck,
    output wire mosi
);
    localparam integer CW = (HALF_PERIOD > 1) ? $clog2(HALF_PERIOD) : 1;
    localparam integer HIGH = (HALF_PERIOD > 1) ? HALF_PERIOD : 2; // clocks with CS high
    localparam [1:0] IDLE=0, SHIFT=1, OPEN=2, GAP=3; // OPEN: between bytes, CS low
    logic [1:0] state;
    logic [CW-1:0] div;
    logic [4:0] remaining;
    logic [31:0] tx_shift;
    logic [PAUSE_BITS-1:0] pause;
    logic enable_phase;          // sending WREN; the write waits in tx_shift
    logic writing;               // kind of the burst
    logic held;                  // rdata is the byte at `address`
    logic closing;               // this burst takes no more bytes
    wire tick = div == HALF_PERIOD-1;
    wire differs = seek || request && !ready && wr != writing;
    assign mosi = enable_phase ? remaining == 5'd2 || remaining == 5'd1 : tx_shift[31];
    assign ready = wr ? state == IDLE || state == OPEN && writing && !enable_phase && !closing
                      : held;
    always_ff @(posedge clk) begin
        if (rst) begin
            state <= IDLE; cs_n <= 1; sck <= 0; div <= 0; pause <= 0;
            rdata <= 0; tx_shift <= 0; remaining <= 0; enable_phase <= 0;
            writing <= 0; held <= 0; closing <= 0;
        end else begin
            div <= tick ? '0 : div+1'b1;
            if (differs) closing <= 1;
            if (seek || request && ready) held <= 0;
            case (state)
                IDLE: begin
                    closing <= 0;
                    div <= 0;
                    if (request && (wr || !held)) begin
                        writing <= wr; enable_phase <= wr;
                        tx_shift <= {7'b0000001,!wr,1'b0,address,wdata};
                        remaining <= wr ? 5'd7 : 5'd31;
                        cs_n <= 0; state <= SHIFT;
                    end
                end
                SHIFT:
                    // A byte being read ahead can be dropped; one being written cannot.
                    if (!sck && !writing && (closing || differs)) begin
                        cs_n <= 1; div <= 0; state <= GAP;
                    end else if (tick) begin
                        if (!sck) begin
                            sck <= 1;
                            if (!writing) rdata <= {rdata[6:0],miso};
                        end else begin
                            sck <= 0;
                            remaining <= remaining-1'b1;
                            if (!enable_phase) tx_shift <= {tx_shift[30:0],1'b0};
                            if (remaining == 0) begin
                                held <= !writing && !closing && !seek;
                                pause <= 0; state <= OPEN;
                            end
                        end
                    end
                OPEN: begin
                    pause <= pause+1'b1;
                    div <= 0;
                    if (!closing && !differs && !enable_phase && request && ready) begin
                        tx_shift[31:24] <= wdata; remaining <= 5'd7;
                        state <= SHIFT;
                    end else if (closing || differs || enable_phase || &pause) begin
                        cs_n <= 1; state <= GAP;
                    end
                end
                GAP: if (div != HIGH-1) div <= div+1'b1;
                else begin
                    div <= 0; state <= IDLE;
                    if (enable_phase) begin
                        enable_phase <= 0; remaining <= 5'd31;
                        cs_n <= 0; state <= SHIFT;
                    end
                end
            endcase
        end
    end
endmodule
