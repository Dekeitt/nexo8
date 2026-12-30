`timescale 1ns/1ps
module tb_alu;
    logic [7:0] a, b;
    logic [2:0] op;
    logic cin, z, c;
    logic [7:0] result;
    integer i, j, k, t, expected, expected_c, count;
    nexo8_alu dut(.a(a), .b(b), .op(op), .cin(cin),
                  .result(result), .z(z), .c(c));
    initial begin
        count = 0;
        for (t = 0; t < 6; t = t + 1)
            for (k = 0; k < 2; k = k + 1)
                for (i = 0; i < 256; i = i + 1)
                    for (j = 0; j < 256; j = j + 1) begin
                        a = i[7:0]; b = j[7:0]; op = t[2:0]; cin = k[0];
                        expected_c = k;
                        case (t)
                            0: begin expected = i + j; expected_c = expected > 255; end
                            1: begin expected = i + j + k; expected_c = expected > 255; end
                            2: begin expected = i - j; expected_c = i >= j; end
                            3: expected = i & j;
                            4: expected = i | j;
                            5: expected = i ^ j;
                        endcase
                        #1;
                        if (result !== expected[7:0] ||
                            c !== expected_c[0] || z !== (expected[7:0] == 0))
                            $fatal(1, "Mismatch op=%d a=%d b=%d cin=%d", t,i,j,k);
                        count = count + 1;
                    end
        $display("PASS: %0d ALU vectors", count);
        $finish;
    end
endmodule
