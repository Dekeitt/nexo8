`timescale 1ns/1ps
// Random accesses to the chip's video memory and RAM, against plain arrays. Few addresses,
// so that they meet, and pixel writes that respect `busy`.
module tb_memory;
    logic clk = 0;
    always #5 clk = ~clk;
    logic en = 0, ram_en = 0;
    logic [13:0] addr = 0;
    logic [3:0] we = 0;
    logic [1:0] ram_we = 0;
    logic [15:0] d = 0;
    wire [15:0] q, ram_q;
    wire busy;
    nexo8_vram vram (.clk(clk), .en(en), .addr(addr), .we(we), .d(d), .q(q), .busy(busy));
    nexo8_ram ram (.clk(clk), .en(ram_en), .addr(addr[13:2]), .we(ram_we), .d(d), .q(ram_q));
    logic [15:0] video [0:16383];
    logic [15:0] main [0:4095];
    logic [15:0] want = 0, ram_want = 0;
    logic check = 0, ram_check = 0;
    integer reads = 0, pixels = 0, delayed = 0, ram_reads = 0, k, n;
    wire [1:0] mixed = {we[3] ^ we[2], we[1] ^ we[0]};
    task step;
        begin
            #1;                                  // `busy` does not depend on the inputs
            if (busy && mixed != 0) we = 0;      // the mover would wait
            @(posedge clk);
            // A word that was never written stays unknown, so all are written first.
            check = en && we == 0; want = video[addr];
            for (k = 0; k < 4; k = k + 1) if (en && we[k]) video[addr][4*k +: 4] = d[4*k +: 4];
            if (en && mixed != 0) pixels = pixels + 1;
            if (en && busy) delayed = delayed + 1;
            if (ram_en && ram_we == 0) begin ram_check = 1; ram_want = main[addr[13:2]]; end
            else if (ram_en) ram_check = 0;      // nobody reads the output after a write
            for (k = 0; k < 2; k = k + 1) if (ram_en && ram_we[k]) main[addr[13:2]][8*k +: 8] = d[8*k +: 8];
            @(negedge clk); #1;
            if (check) begin
                reads = reads + 1;
                if (q !== want) $fatal(1, "video %h: %h, not %h", addr, q, want);
            end
            if (ram_check) begin
                ram_reads = ram_reads + 1;
                if (ram_q !== ram_want) $fatal(1, "RAM: %h, not %h", ram_q, ram_want);
            end
        end
    endtask
    initial begin
        repeat (3) @(negedge clk);
        for (n = 0; n < 16384; n = n + 1) begin
            en = 1; we = 15; ram_en = n[1:0] == 0; ram_we = 3; addr = n; d = $urandom; step;
        end
        for (n = 0; n < 200000; n = n + 1) begin
            en = $urandom % 4 != 0; ram_en = $urandom % 3 == 0;
            // Four words of one row and the same ones of the next block, or anywhere.
            addr = $urandom % 8 != 0 ? {1'b0, 1'($urandom), 10'd77, 2'($urandom)} : 14'($urandom);
            d = $urandom;
            case ($urandom % 4) 0: we = $urandom; 1: we = $urandom % 2 ? 12 : 3; default: we = 0; endcase
            ram_we = $urandom % 2 ? $urandom : 0;
            step;
        end
        en = 0; ram_en = 0; repeat (3) step;
        for (n = 0; n < 16384; n = n + 1) begin
            en = 1; we = 0; ram_en = 1; ram_we = 0; addr = n; step;
        end
        if (pixels < 1000 || delayed < 1000) $fatal(1, "too few cases");
        $display("PASS: %0d video reads, %0d pixel writes, %0d accesses with one pending, %0d RAM checks",
                 reads, pixels, delayed, ram_reads);
        $finish;
    end
endmodule
