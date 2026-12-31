`timescale 1ns/1ps
module tb_bus #(
    parameter ROM_FILE = "build/boot.hex",
    parameter USE_SPRAM = 0
);
    logic clk = 0, rst = 1, valid = 0, wr = 0;
    logic [15:0] addr = 0;
    logic [7:0] wdata = 0;
    wire ready, error, done, tx, busy, event_pending;
    wire [7:0] rdata;
    integer i, wait_cycles, expected_wait;
    logic [16:0] rom_next = 17'h1ffff, ram_word = 17'h1ffff; // none
    nexo8_soc_bus #(.ROM_FILE(ROM_FILE), .USE_SPRAM(USE_SPRAM)) dut(
        .clk(clk), .rst(rst), .uart_rx(1'b1), .valid(valid), .wr(wr), .addr(addr), .wdata(wdata),
        .ready(ready), .error(error), .rdata(rdata), .init_done(done),
        .uart_tx(tx), .uart_busy(busy), .event_pending(event_pending),
        .fram_miso(1'b1), .fram_cs_n(), .fram_sck(), .fram_mosi(),
        .gpu_valid(), .gpu_ready(1'b1), .gpu_error(1'b1), .gpu_rdata(8'h00),
        .dma_req(dma_req), .dma_addr(dma_addr), .dma_grant(dma_grant), .dma_q(dma_q)
    );
    // The bytes that RAM must hold, updated by accepted writes.
    logic [7:0] shadow [0:8191];
    integer seed = 1, pick, dma_words = 0, dma_wait = 0, worst_dma = 0;
    logic dma_on = 0, shared = 0, dma_new = 0;
    logic dma_req = 0;
    logic [11:0] dma_addr = 0;
    wire dma_grant;
    wire [15:0] dma_q;
    logic [15:0] dma_expect;
    always @(posedge clk) begin
        if (dma_new && dma_q !== dma_expect)
            $fatal(1,"DMA read %h, expected %h",dma_q,dma_expect);
        dma_new = dma_grant;
        if (dma_grant) begin
            dma_expect = {shadow[{dma_addr,1'b1}],shadow[{dma_addr,1'b0}]};
            dma_words = dma_words+1;
        end
        dma_wait = dma_req && !dma_grant ? dma_wait+1 : 0;
        if (dma_wait > worst_dma) worst_dma = dma_wait;
        if (shared && valid && ready && wr) shadow[addr[12:0]] = wdata;
    end
    always @(negedge clk) begin
        if (!dma_req || dma_new) dma_addr = $urandom(seed);
        dma_req = dma_on && $urandom(seed) % 4 != 0;
    end
    always #5 clk = ~clk;

    task automatic access(input logic write,
                          input logic [15:0] target,
                          input logic [7:0] data, expected,
                          input logic expect_error);
        begin
            @(negedge clk);
            valid = 1; wr = write; addr = target; wdata = data;
            wait_cycles = 0;
            @(posedge clk);
            while (!ready) begin
                wait_cycles = wait_cycles+1;
                if (wait_cycles > 3000) $fatal(1,"bus timeout");
                @(posedge clk);
            end
            if (error !== expect_error)
                $fatal(1,"permission mismatch at %h",target);
            if (!write && !expect_error && rdata !== expected)
                $fatal(1,"read %h got %h expected %h",target,rdata,expected);
            // One wait cycle, or none for the byte that follows the last one read
            // from the same memory. A RAM write discards the word read ahead.
            if (!expect_error && target < 16'h4000 && !write) begin
                expected_wait = 1;
                if (target < 16'h2000) begin
                    if (rom_next == {1'b0, target}) expected_wait = 0;
                    rom_next = (target == 16'h1fff) ? 17'h0 : target + 1;
                end else begin
                    if (ram_word == target[15:1]) expected_wait = 0;
                    ram_word = (target == 16'h3fff) ? 17'h1000 : target[15:1] + target[0];
                end
                // The DMA may take the word read ahead: one more access, no more.
                if (shared ? wait_cycles > 1 : wait_cycles != expected_wait)
                    $fatal(1,"read of %h waited %0d, expected %0d",
                           target, wait_cycles, expected_wait);
            end
            if (write && !expect_error && target < 16'h4000) ram_word = 17'h1ffff;
            if (!expect_error && write && target < 16'h4000 && wait_cycles != 0)
                $fatal(1,"RAM write should be accepted immediately");
            @(negedge clk); valid = 0;
        end
    endtask
    initial begin
        repeat (2) @(negedge clk); #1 rst = 0;
        wait(done);
        // Full visible memory, not just a sample: scrub all 8192 bytes.
        for (i=0;i<8192;i=i+1) access(0, 16'h2000+i, 0, 0, 0);
        // Full-address write/read pass catches swapped lanes and aliasing.
        for (i=0;i<8192;i=i+1)
            access(1,16'h2000+i,(i ^ (i>>8)) & 255,0,0);
        for (i=0;i<8192;i=i+1)
            access(0,16'h2000+i,0,(i ^ (i>>8)) & 255,0);
        access(1,16'h2000,8'haa,0,0);
        access(1,16'h2001,8'h55,0,0);
        access(0,16'h2000,0,8'haa,0);
        access(0,16'h2001,0,8'h55,0);
        access(0,16'h0000,0,8'h13,0); // LDX in default boot ROM
        access(0,16'h1fff,0,8'h00,0);
        access(1,16'h1fff,8'h12,0,1);
        access(0,16'hc000,0,0,1);
        access(1,16'hc000,8'h12,0,1);
        access(0,16'hfdff,0,0,1);
        access(0,16'hff00,0,0,1);
        access(1,16'hff01,1,0,1);
        access(0,16'hff01,0,1,0);
        // Both streams at once, across a word, and a write over the byte read ahead.
        access(0,16'h0000,0,8'h13,0);
        access(0,16'h2010,0,8'h10,0);
        access(0,16'h0001,0,8'h00,0);
        access(0,16'h2011,0,8'h11,0);
        access(0,16'h2012,0,8'h12,0);
        access(1,16'h2013,8'h99,0,0);
        access(0,16'h0002,0,8'h15,0);
        access(0,16'h2013,0,8'h99,0);
        access(0,16'h3fff,0,8'he0,0);
        access(0,16'h2000,0,8'haa,0);

        // Periodic timer events exist independently of the mask. Verify W1C
        // collision: a fresh tick must win over acknowledging the old one.
        access(0,16'hff06,0,0,0);
        access(0,16'hff07,0,2,0);
        if(event_pending) $fatal(1,"masked timer woke CPU");
        access(1,16'hff06,8'hfe,0,0);
        access(0,16'hff06,0,2,0);
        if(!event_pending) $fatal(1,"unmasked timer event lost");
        wait(!dut.tick_due); wait(dut.tick_due); @(negedge clk); valid=1; wr=1; addr=16'hff07; wdata=2;
        @(posedge clk); if(!ready || error || !dut.tick_due) $fatal(1,"bad same-edge timer ack setup");
        #1; if(!event_pending) $fatal(1,"new tick lost to simultaneous W1C");
        @(negedge clk); valid=0;
        access(1,16'hff07,2,0,0);
        access(0,16'hff07,0,0,0);
        if(event_pending) $fatal(1,"timer ack failed");
        access(1,16'hff06,0,0,0);

        // Random CPU traffic while the DMA port asks for random words. Both must
        // always read what the CPU last wrote, and neither may starve.
        for (i=0;i<8192;i=i+1) begin
            shadow[i] = $urandom(seed);
            access(1,16'h2000+i,shadow[i],0,0);
        end
        dma_on = 1;
        pick = 0;
        for (i=0;i<60000;i=i+1) begin
            // Mostly sequential, as code and copies are.
            pick = ($urandom(seed) % 4 == 0) ? $urandom(seed) % 8192 : (pick + 1) % 8192;
            shared = 1;
            if ($urandom(seed) % 3 == 0) begin
                access(1,16'h2000+pick,i & 255,0,0);
            end else access(0,16'h2000+pick,0,shadow[pick],0);
        end
        @(negedge clk); dma_on = 0;
        if (dma_words < 20000 || worst_dma > 4)
            $fatal(1,"DMA got %0d words, longest wait %0d",dma_words,worst_dma);
        shared = 0; ram_word = 17'h1ffff;

        // Cancel a pending memory response before the acceptance edge.
        @(negedge clk); valid = 1; wr = 0; addr = 16'h2000;
        @(posedge clk); #1;
        if (!ready) $fatal(1,"no pending response");
        ram_word = 17'h1ffff; rom_next = 17'h1ffff;
        @(negedge clk); rst = 1; valid = 0;
        #1; if (ready) $fatal(1,"reset failed to cancel response");
        @(posedge clk); #1;
        if (done) $fatal(1,"reset did not restart scrub");
        @(negedge clk); #1 rst = 0;
        wait(done);
        access(0,16'hff06,0,0,0);
        // Second full scrub; old contents must not survive reset.
        for (i=0;i<8192;i=i+1) access(0,16'h2000+i,0,0,0);
        $display("PASS: whole RAM write/read, byte masks, map permissions, event mask/W1C collision and reset scrub (SPRAM=%0d)", USE_SPRAM);
        $finish;
    end
    initial begin #4000000; $fatal(1,"bus test timeout"); end
endmodule
