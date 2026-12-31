`timescale 1ns/1ps
// Nexo2D: 320x240 text, tile and sprite engine with a block mover (DMA).
// There is no frame buffer. One painter composes each line in a line buffer just
// before it is shown: layer A, then sprites, then layer B. Text, tiles and sprites
// differ only in where their groups of 4 pixels come from.
//
// One clock is one pixel. A line lasts 400 clocks and is shown twice (640x480 at
// 60 Hz), which leaves 800 memory slots to compose it. Slot priority:
//   1. CPU, in one slot of every eight, so its wait is bounded
//   2. painter: at most 630 slots per line, so it fits in the other 700
//   3. CPU, in any slot the painter does not want
//   4. block mover, in the rest
// Registers and data formats: docs/gpu-m4.md.
module nexo8_gpu #(parameter USE_SPRAM = 0)(
    input logic clk, rst,
    // CPU: same valid/ready/error contract as the SoC bus.
    // 4000-BFFF video memory, FE00-FE1F registers.
    input logic valid, wr,
    input logic [15:0] addr,
    input logic [7:0] wdata,
    output logic ready, error,
    output logic [7:0] rdata,
    output wire event_pending,
    // The block mover reads words of main RAM; data comes the cycle after a grant.
    output wire dma_req,
    output wire [11:0] dma_addr,
    input logic dma_grant,
    input logic [15:0] dma_q,
    // Video, one pixel per clock. Syncs are active low.
    output logic [3:0] red, green, blue,
    output logic hsync, vsync, active
);
    // ---------------------------------------------------------------- CPU bus
    logic display_on, a_on, spr_on, b_on, a_mono, b_mono, spr_big;
    logic [3:0] a_tpal, b_tpal, a_pat, b_pat, spr_pat;
    logic [2:0] a_map, b_map;
    logic [6:0] spr_table;
    logic [8:0] a_sx, b_sx;
    logic [7:0] a_sy, b_sy, line_match, line;
    logic [2:0] events, event_mask;    // 0 vertical blank, 1 line, 2 block
    logic late;                        // a line was not ready in time
    logic [7:0] pal_index, pal_low;
    logic [15:0] vq;                   // word read in the previous cycle
    logic cpu_data;                    // ... and it is for the CPU
    wire cpu_go, block_busy;

    wire sel_vram = addr[15] ^ addr[14];
    wire sel_reg = addr[15:5] == 11'b1111_1110_000;
    wire [4:0] r = addr[4:0];
    wire known = wr ? (r <= 5'h12 && r != 5'h0e) || (r >= 5'h14 && r <= 5'h1e)
                    : r[4:2] == 3'b011;
    // Block registers hold the CPU back while a block is moving; nothing is lost.
    wire held = wr && r >= 5'h14 && block_busy;
    always_comb begin
        error = valid && !rst && !sel_vram && !(sel_reg && known);
        ready = error || (valid && !rst &&
                          (sel_vram ? (wr ? cpu_go : cpu_data) : !held));
        case (r[1:0])
            2'd0: rdata = line;
            2'd1: rdata = {late, 4'b0, events};
            2'd2: rdata = {7'b0, block_busy};
            default: rdata = {5'b0, event_mask};
        endcase
        if (sel_vram) rdata = addr[0] ? vq[15:8] : vq[7:0];
    end
    wire reg_write = valid && ready && !error && wr && sel_reg;
    assign event_pending = |(events & event_mask);

    // ----------------------------------------------------------- video timing
    logic [8:0] h;                     // 0..399
    logic [9:0] v;                     // 0..524, output lines
    logic frame_on, bank;              // bank: line buffer half being composed
    wire line_end = h == 9'd399;
    wire [9:0] next_v = v == 10'd524 ? 10'd0 : v + 10'd1;
    // Line n is composed while line n-1 is shown; line 0, at the end of blanking.
    wire frame_start = line_end && next_v == 10'd523;
    wire pair_start = line_end && !next_v[0] && next_v < 10'd480;
    wire compose = display_on && (frame_start ||
                                  (pair_start && frame_on && next_v != 10'd478));
    always_ff @(posedge clk) begin
        if (rst) begin
            h <= 9'd0; v <= 10'd480; frame_on <= 1'b0; bank <= 1'b0; line <= 8'd0;
        end else begin
            h <= line_end ? 9'd0 : h + 9'd1;
            if (line_end) v <= next_v;
            if (frame_start) frame_on <= display_on;
            if (pair_start) bank <= !bank;
            if (compose) line <= frame_start ? 8'd0 : next_v[8:1] + 8'd1;
        end
    end

    // ---------------------------------------------------------------- painter
    // One memory access per state visit. Each address depends on the word that the
    // previous access returned, which is used in the cycle it arrives.
    typedef enum logic [2:0] {
        P_IDLE, P_CLEAR, P_CELL, P_TILE, P_SCAN, P_ATTR, P_SPRITE
    } paint_t;
    paint_t ps;
    logic layer_b;
    logic [5:0] index;                 // map column or sprite number
    logic [8:0] px;                    // screen x of the cell, modulo 512
    logic [1:0] part;                  // group of 4 pixels within the cell
    logic word_new;                    // the word for this state is at vq now
    logic [15:0] word_held;
    logic [7:0] spr_x;
    logic [3:0] spr_dy;
    wire [15:0] cell_word = word_new ? vq : word_held;
    wire mono = layer_b ? b_mono : a_mono;
    wire [3:0] pat = layer_b ? b_pat : a_pat;
    wire [7:0] ly = line + (layer_b ? b_sy : a_sy);
    wire flip_x = cell_word[12], flip_y = cell_word[13];

    // In P_ATTR the word is the sprite's {x, y}; if it is not on this line, the
    // same slot already reads the next sprite.
    wire [7:0] dy = line - cell_word[7:0];
    wire hit = dy[7:4] == 4'd0 && (spr_big || !dy[3]);
    wire [3:0] row = spr_dy ^ {spr_big && flip_y, {3{flip_y}}};
    wire [1:0] group = part ^ {spr_big && flip_x, flip_x};

    logic [13:0] paint_addr;
    always_comb case (ps)
        P_TILE:
            if (mono) paint_addr = {pat, cell_word[7:0], ly[2:1]};
            else paint_addr = {pat + {cell_word[15:14], cell_word[7:6]}, cell_word[5:0],
                               ly[2:0] ^ {3{flip_y}}, group[0]};
        P_SCAN: paint_addr = {spr_table, index, 1'b0};
        P_ATTR: paint_addr = hit ? {spr_table, index, 1'b1}
                                 : {spr_table, index + 6'd1, 1'b0};
        P_SPRITE:
            if (spr_big) paint_addr = {spr_pat + cell_word[7:4], cell_word[3:0], row, group};
            else paint_addr = {spr_pat + {1'b0, cell_word[14], cell_word[7:6]},
                               cell_word[5:0], row[2:0], group[0]};
        default: paint_addr = {layer_b ? b_map : a_map, ly[7:3], index};
    endcase

    // ----------------------------------------------------------- memory slots
    wire paint_req = ps != P_IDLE && ps != P_CLEAR;
    wire cpu_req = valid && !rst && sel_vram && !cpu_data;
    assign cpu_go = cpu_req && (h[2:0] == 3'd0 || !paint_req);
    wire paint_go = paint_req && !cpu_go;
    wire block_req, block_we;
    wire vram_busy;
    wire block_go = block_req && !cpu_go && !paint_req && !vram_busy;
    wire [13:0] block_addr;
    wire [15:0] block_data;
    wire [3:0] block_mask;
    nexo8_vram #(.USE_SPRAM(USE_SPRAM)) vram (
        .clk(clk), .en(cpu_go || paint_go || block_go),
        // 4000-BFFF becomes contiguous by inverting address bit 14.
        .addr(cpu_go ? {!addr[14], addr[13:1]} : paint_go ? paint_addr : block_addr),
        .we(cpu_go ? {{2{wr && addr[0]}}, {2{wr && !addr[0]}}}
                   : (block_go && block_we) ? block_mask : 4'b0000),
        .d(cpu_go ? {wdata, wdata} : block_data), .q(vq), .busy(vram_busy));

    // -------------------------------------------------------- painter control
    logic group_new, group_mono, group_flip, group_solid, group_odd, group_half;
    logic [8:0] group_x;
    logic [3:0] group_pal, ink, paper, half_bits;
    wire painting = ps != P_IDLE || group_new || group_half;
    logic was_painting;
    task automatic start_layer(input logic b);
        begin
            ps <= P_CELL; layer_b <= b;
            index <= b ? b_sx[8:3] : a_sx[8:3];
            px <= 9'd0 - {6'd0, b ? b_sx[2:0] : a_sx[2:0]};
        end
    endtask
    task automatic after_sprites;
        if (b_on) start_layer(1'b1); else ps <= P_IDLE;
    endtask
    task automatic after_a;
        if (spr_on) begin ps <= P_SCAN; index <= 6'd0; end else after_sprites();
    endtask
    always_ff @(posedge clk) begin
        word_new <= 1'b0; group_new <= 1'b0;
        group_half <= group_new && group_mono;
        was_painting <= painting && !rst;
        if (word_new) word_held <= vq;
        if (rst) begin
            ps <= P_IDLE; layer_b <= 1'b0; index <= 6'd0; px <= 9'd0; part <= 2'd0;
            group_half <= 1'b0;
        end else if (compose) begin
            part <= 2'd0; px <= 9'd0;
            if (a_on) start_layer(1'b0); else begin ps <= P_CLEAR; layer_b <= 1'b0; end
        end else if (ps == P_CLEAR) begin
            px <= px + 9'd4;
            if (px == 9'd316) after_a();
        end else if (paint_go) case (ps)
            P_CELL: begin word_new <= 1'b1; index <= index + 6'd1; ps <= P_TILE; end
            P_TILE: begin
                group_new <= 1'b1;
                part[0] <= !mono && !part[0];
                if (mono || part[0]) begin
                    px <= px + 9'd8;
                    // px is negative (>= 504) only in the first cell.
                    if (px < 9'd312 || px >= 9'd504) ps <= P_CELL;
                    else if (layer_b) ps <= P_IDLE;
                    else after_a();
                end
            end
            P_SCAN: begin word_new <= 1'b1; ps <= P_ATTR; end
            P_ATTR: begin
                word_new <= 1'b1;
                spr_x <= cell_word[15:8]; spr_dy <= dy[3:0];
                if (hit) ps <= P_SPRITE;
                else begin
                    index <= index + 6'd1;
                    if (index == 6'd63) after_sprites();
                end
            end
            default: begin // P_SPRITE
                group_new <= 1'b1;
                part <= part + 2'd1;
                if (part == {spr_big, 1'b1}) begin
                    part <= 2'd0; index <= index + 6'd1;
                    if (index == 6'd63) after_sprites(); else ps <= P_SCAN;
                end
            end
        endcase
        if (paint_go && (ps == P_TILE || ps == P_SPRITE)) begin
            group_mono <= ps == P_TILE && mono;
            group_flip <= flip_x;
            group_solid <= ps == P_TILE && !layer_b;
            group_odd <= ly[0];
            group_x <= (ps == P_TILE ? px : {cell_word[15], spr_x}) + {5'd0, part, 2'b00};
            group_pal <= ps == P_TILE && mono ? (layer_b ? b_tpal : a_tpal)
                                              : cell_word[11:8];
            ink <= cell_word[11:8]; paper <= cell_word[15:12];
        end

    end

    // Four pixels per cycle into the line buffer, at any x. Colour 0 of sprites and
    // of layer B leaves what is underneath.
    wire clearing = ps == P_CLEAR;
    wire [7:0] glyph = group_odd ? vq[15:8] : vq[7:0];
    wire [3:0] bits = group_half ? half_bits : glyph[7:4];
    always_ff @(posedge clk) if (group_new) half_bits <= glyph[3:0];
    wire [8:0] wx = clearing ? px : group_x + {6'd0, group_half, 2'b00};
    wire put = group_new || group_half;
    wire [15:0] raster = {vq[7:0], vq[15:8]};   // leftmost pixel in the high nibble
    wire [31:0] shown;
    genvar i;
    generate for (i = 0; i < 4; i = i + 1) begin : g_lane
        // Lane i keeps the pixels whose x modulo 4 is i.
        wire [1:0] n = i[1:0] - wx[1:0];        // which of the four lands here
        wire [1:0] m = group_flip ? ~n : n;
        wire [3:0] deep = m == 2'd0 ? raster[15:12] : m == 2'd1 ? raster[11:8]
                        : m == 2'd2 ? raster[7:4] : raster[3:0];
        wire flat = n == 2'd0 ? bits[3] : n == 2'd1 ? bits[2] : n == 2'd2 ? bits[1] : bits[0];
        wire [3:0] colour = group_mono ? (flat ? ink : paper) : deep;
        wire [6:0] at = wx[8:2] + {6'd0, i[1:0] < wx[1:0]};
        // Positions 80-127 are never shown, so clipping needs no comparison: they are
        // past the end of the memory.
        wire we = clearing || (put && (group_solid || colour != 4'd0));
        logic [7:0] mem [0:159];
        logic [7:0] q;
        assign shown[8*i +: 8] = q;
        always_ff @(posedge clk) begin
            if (we) mem[{at, bank}] <= clearing ? 8'd0 : {group_pal, colour};
            q <= mem[{h[8:2], !bank}];
        end
    end endgenerate

    // --------------------------------------------------- palette and video out
    logic [11:0] palette [0:255];
    logic [11:0] colour_q;
    logic [1:0] lane, act, hs, vs;
    wire [7:0] colour_index = shown[8*lane +: 8];
    always_ff @(posedge clk) begin
        if (reg_write && r == 5'h12) palette[pal_index] <= {wdata[3:0], pal_low};
        colour_q <= palette[colour_index];
        lane <= h[1:0];
        act <= {act[0], h < 9'd320 && v < 10'd480 && frame_on && display_on};
        hs <= {hs[0], !(h >= 9'd328 && h < 9'd376)};
        vs <= {vs[0], !(v == 10'd490 || v == 10'd491)};
        {red, green, blue} <= act[1] ? colour_q : 12'h000;
        active <= act[1]; hsync <= hs[1]; vsync <= vs[1];
        if (rst) begin
            act <= 2'b00; hs <= 2'b11; vs <= 2'b11;
            active <= 1'b0; hsync <= 1'b1; vsync <= 1'b1;
        end
    end

    // ------------------------------------------------------------ block mover
    // Rectangles of 16-bit words: 4 pixels, a map cell or half a sprite entry.
    typedef enum logic [1:0] {B_IDLE, B_READ, B_WRITE} block_t;
    block_t bs;
    logic [15:1] src, dst;
    logic [7:0] width, height, src_skip, dst_skip, left, rows;
    logic [15:0] fill, block_held;
    logic filling, keyed, backward, data_new, data_ram;
    assign block_busy = bs != B_IDLE;
    wire from_ram = src[15:14] == 2'b00;
    assign dma_req = bs == B_READ && from_ram;
    assign dma_addr = src[12:1];
    assign block_req = bs == B_WRITE || (bs == B_READ && !from_ram);
    assign block_we = bs == B_WRITE;
    wire [15:1] block_at = block_we ? dst : src;
    assign block_addr = {!block_at[14], block_at[13:1]};
    assign block_data = filling ? fill : !data_new ? block_held : data_ram ? dma_q : vq;
    assign block_mask = {|block_data[15:12], |block_data[11:8],
                         |block_data[7:4], |block_data[3:0]} | {4{!keyed}};
    wire row_done = left == 8'd1;
    wire block_done = block_go && block_we && row_done && rows == 8'd1;
    function automatic logic [15:1] advance(input logic [15:1] at, input logic [7:0] skip);
        logic [15:1] step;
        begin
            step = {7'd0, row_done ? skip : 8'd0};
            // at + step + 1, or at - step - 1
            advance = backward ? at + ~step : at + step + 15'd1;
        end
    endfunction
    always_ff @(posedge clk) begin
        data_new <= 1'b0;
        if (data_new) block_held <= data_ram ? dma_q : vq;
        if (rst) bs <= B_IDLE;
        else case (bs)
            B_READ: if (from_ram ? dma_grant : block_go) begin
                data_new <= 1'b1; data_ram <= from_ram; bs <= B_WRITE;
            end
            B_WRITE: if (block_go) begin
                dst <= advance(dst, dst_skip);
                if (!filling) src <= advance(src, src_skip);
                left <= row_done ? width : left - 8'd1;
                if (row_done) rows <= rows - 8'd1;
                bs <= block_done ? B_IDLE : filling ? B_WRITE : B_READ;
            end
            default: if (reg_write && r == 5'h1e) begin
                bs <= wdata[0] ? B_WRITE : B_READ;
                filling <= wdata[0]; keyed <= wdata[1]; backward <= wdata[2];
                left <= width; rows <= height;
            end
        endcase
        if (reg_write) case (r)
            5'h14: src[7:1] <= wdata[7:1];
            5'h15: src[15:8] <= wdata;
            5'h16: dst[7:1] <= wdata[7:1];
            5'h17: dst[15:8] <= wdata;
            5'h18: width <= wdata;
            5'h19: height <= wdata;
            5'h1a: src_skip <= wdata;
            5'h1b: dst_skip <= wdata;
            5'h1c: fill[7:0] <= wdata;
            5'h1d: fill[15:8] <= wdata;
            default: begin end
        endcase
    end

    // ---------------------------------------------------- registers and events
    always_ff @(posedge clk) begin
        cpu_data <= cpu_go && !wr;
        if (rst) begin
            {spr_big, b_mono, a_mono, b_on, spr_on, a_on, display_on} <= 7'd0;
            events <= 3'd0; event_mask <= 3'd0; late <= 1'b0;
        end else begin
            // A new event wins over a simultaneous acknowledge.
            events <= (events & ~(reg_write && r == 5'h0d ? wdata[2:0] : 3'd0)) |
                      {block_done, was_painting && !painting && line == line_match,
                       line_end && next_v == 10'd480};
            if (compose && painting) late <= 1'b1;
            else if (reg_write && r == 5'h0d && wdata[7]) late <= 1'b0;
            if (reg_write) case (r)
                5'h00: {spr_big, b_mono, a_mono, b_on, spr_on, a_on, display_on} <= wdata[6:0];
                5'h0f: event_mask <= wdata[2:0];
                default: begin end
            endcase
        end
        if (reg_write) case (r)
            5'h01: {b_tpal, a_tpal} <= wdata;
            5'h02: {b_map, a_map} <= {wdata[6:4], wdata[2:0]};
            5'h03: {b_pat, a_pat} <= wdata;
            5'h04: spr_pat <= wdata[3:0];
            5'h05: spr_table <= wdata[6:0];
            5'h06: a_sx[7:0] <= wdata;
            5'h07: a_sx[8] <= wdata[0];
            5'h08: a_sy <= wdata;
            5'h09: b_sx[7:0] <= wdata;
            5'h0a: b_sx[8] <= wdata[0];
            5'h0b: b_sy <= wdata;
            5'h0c: line_match <= wdata;
            5'h10: pal_index <= wdata;
            5'h11: pal_low <= wdata;
            5'h12: pal_index <= pal_index + 8'd1;
            default: begin end
        endcase
    end
endmodule
