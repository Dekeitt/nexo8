`timescale 1ns/1ps
// Runs a list of bus writes, then prints one frame and the final video memory.
// With NOISE, a CPU that never rests and the block mover compete with the painter;
// both only touch memory in ways that keep its contents.
module tb_gpu #(parameter USE_SPRAM = 0);
    logic clk = 0, rst = 1, valid = 0, wr = 0, dma_grant = 0;
    logic [15:0] addr = 0, dma_q = 0;
    logic [7:0] wdata = 0;
    wire ready, error, event_pending, dma_req, hsync, vsync, active;
    wire [7:0] rdata;
    wire [11:0] dma_addr;
    wire [3:0] red, green, blue;
    nexo8_gpu #(.USE_SPRAM(USE_SPRAM)) dut(.clk(clk), .rst(rst), .valid(valid), .wr(wr),
        .addr(addr), .wdata(wdata), .ready(ready), .error(error), .rdata(rdata),
        .event_pending(event_pending), .dma_req(dma_req), .dma_addr(dma_addr),
        .dma_grant(dma_grant), .dma_q(dma_q), .red(red), .green(green), .blue(blue),
        .hsync(hsync), .vsync(vsync), .active(active));
    always #5 clk = ~clk;

    logic [15:0] image [0:16383];      // initial video memory
    logic [15:0] main_ram [0:4095];
    logic [23:0] script [0:4095];      // {address, data}; FFFFFF ends
    string dir;
    integer noise = 0, frame = 0, seed = 1, n, waited, worst_wait = 0, errors = 0;
    logic [7:0] got;

    // Main RAM grants the block mover at random and returns junk otherwise.
    always @(negedge clk) dma_grant = $urandom(seed) % 3 != 0;
    always @(posedge clk) dma_q <= dma_req && dma_grant ? main_ram[dma_addr] : 16'hxxxx;

    task automatic access(input logic write, input logic [15:0] at, input logic [7:0] data);
        begin
            valid = 1; wr = write; addr = at; wdata = data; waited = 0;
            #1;
            while (!ready) begin @(negedge clk); #1; waited = waited + 1; end
            if (error) errors = errors + 1;
            got = rdata;
            @(negedge clk); valid = 0; wdata = 8'hxx;
        end
    endtask
    task automatic wait_block;
        begin got = 1; while (got[0]) access(0, 16'hfe0e, 0); end
    endtask

    // Painter cost of each line, in clocks, and the CPU's worst wait for memory.
    integer cost = 0, worst_cost = 0;
    logic composing = 0;
    always @(posedge clk) begin
        if (dut.compose) begin composing = 1; cost = 0; end
        else if (composing) begin
            cost = cost + 1;
            if (!dut.painting) begin
                composing = 0;
                if (cost > worst_cost) worst_cost = cost;
            end
        end
    end

    // Frame capture, checking 640x480 timing in halved pixels.
    logic capture = 0;
    logic [11:0] first [0:319];
    integer x = 0, out_line = 0, since_h = 0, since_v = 0, low_h = 0, lines_low_v = 0, file;
    logic old_h = 1, old_v = 1, old_active = 0;
    always @(posedge clk) begin
        #1;
        since_h = since_h + 1;
        if (!hsync) low_h = low_h + 1;
        if (old_h && !hsync) begin
            if (capture && since_h != 400) $fatal(1, "hsync period %0d", since_h);
            since_h = 0; low_h = 1; since_v = since_v + 1;
            if (!vsync) lines_low_v = lines_low_v + 1;
        end
        if (!old_h && hsync && capture && low_h != 48) $fatal(1, "hsync width %0d", low_h);
        if (old_v && !vsync) begin
            if (capture && since_v != 525) $fatal(1, "vsync period %0d", since_v);
            since_v = 0;
        end
        old_h = hsync; old_v = vsync;
        if (capture && !active && {red, green, blue} !== 12'h000) $fatal(1, "colour while blanked");
        if (capture && active) begin
            if (out_line[0] == 0) first[x] = {red, green, blue};
            else if (first[x] !== {red, green, blue}) $fatal(1, "repeated line differs");
            x = x + 1;
        end
        if (capture && old_active && !active) begin
            if (x != 320) $fatal(1, "%0d pixels in line %0d", x, out_line);
            if (out_line[0]) begin
                for (integer k = 0; k < 320; k = k + 1) $fwrite(file, "%h", first[k]);
                $fwrite(file, "\n");
            end
            x = 0; out_line = out_line + 1;
        end
        old_active = active;
    end

    initial begin
        if (!$value$plusargs("DIR=%s", dir)) $fatal(1, "missing DIR");
        if ($value$plusargs("NOISE=%d", noise)) seed = noise;
        if (!$value$plusargs("FRAME=%d", frame)) frame = 0;
        $readmemh({dir, "/ram.hex"}, main_ram);
        $readmemh({dir, "/vram.hex"}, image);
        for (n = 0; n < 4096; n = n + 1) script[n] = 24'hffffff;
        $readmemh({dir, "/script.hex"}, script);
        file = $fopen({dir, "/frame.txt"}, "w");
        repeat (3) @(negedge clk);
        rst = 0;
        for (n = 0; n < 16384; n = n + 1) g_access.load(n);
        n = 0;
        while (script[n] !== 24'hffffff) begin
            access(1, script[n][23:8], script[n][7:0]);
            if (noise && $urandom(seed) % 4 == 0) begin
                access(0, 16'h4000 + ($urandom(seed) % 32768), 0);
            end
            // Block moves are tested while lines are being composed.
            if (!frame && script[n][23:8] == 16'hfe00) begin
                dut.v = 10'd521; // skip most of the blanking
                @(posedge dut.frame_start); @(negedge clk);
            end
            n = n + 1;
        end
        wait_block();
        if (frame) begin
            if (noise) begin // move a block onto itself, over and over
                access(1, 16'hfe18, 8'd200); access(1, 16'hfe19, 8'd80);
                access(1, 16'hfe1a, 8'd0); access(1, 16'hfe1b, 8'd0);
            end
            @(posedge dut.frame_start); @(negedge clk);
            capture = 1; worst_cost = 0;
            fork
                wait (out_line == 480);
                while (noise && out_line < 480) begin : cpu
                    logic [15:0] at;
                    logic [15:0] word;
                    if (!dut.block_busy && out_line < 380) begin
                        access(1, 16'hfe14, 0); access(1, 16'hfe15, 8'h50);
                        access(1, 16'hfe16, 0); access(1, 16'hfe17, 8'h50);
                        access(1, 16'hfe1e, 0);
                    end
                    at = 16'h4000 + ($urandom(seed) % 32768);
                    access(0, at, 0);
                    if (waited > worst_wait) worst_wait = waited;
                    word = g_access.peek({!at[14], at[13:1]});
                    if (got !== (at[0] ? word[15:8] : word[7:0])) $fatal(1, "CPU read %h", at);
                    access(1, at, got);
                    if (waited > worst_wait) worst_wait = waited;
                end
            join
            capture = 0;
            repeat (400) @(negedge clk);
            wait_block();
            access(0, 16'hfe0d, 0);
            if (got[7]) $fatal(1, "a line was late");
            if (!got[0]) $fatal(1, "no vertical blank event");
        end
        $fclose(file);
        file = $fopen({dir, "/vram.out"}, "w");
        for (n = 0; n < 16384; n = n + 1) $fwrite(file, "%h\n", g_access.peek(n));
        $fclose(file);
        $display("STATS %0d %0d %0d", worst_cost, worst_wait, errors);
        $finish;
    end
    initial begin #40000000; $fatal(1, "timeout"); end

    generate if (USE_SPRAM) begin : g_access
        task load(input integer k); dut.vram.g_spram.ram.mem[k] = image[k]; endtask
        function [15:0] peek(input integer k); peek = dut.vram.g_spram.ram.mem[k]; endfunction
    end else begin : g_access
        task load(input integer k); dut.vram.g_portable.mem[k] = image[k]; endtask
        function [15:0] peek(input integer k); peek = dut.vram.g_portable.mem[k]; endfunction
    end endgenerate
endmodule
