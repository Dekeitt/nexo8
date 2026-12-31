`timescale 1ns/1ps
// Nexo8 ALU. One adder serves ADD/ADC/SUB/CMP: a - b = a + ~b + 1, whose carry
// out is already C = "no borrow". CMP selects SUB and control discards result.
module nexo8_alu (
    input  logic [7:0] a, b,
    input  logic [2:0] op,
    input  logic       cin,
    output logic [7:0] result,
    output logic       z, c
);
    logic [7:0] addend, sum;
    logic carry_in, carry_out, unused;
    assign addend = (op == 3'd2) ? ~b : b;
    assign carry_in = (op == 3'd1) ? cin : (op == 3'd2);
    // Carry-in enters through an extra low bit, so synthesis infers one chain.
    assign {carry_out, sum, unused} = {1'b0, a, 1'b1} + {1'b0, addend, carry_in};

    always_comb begin
        c = cin; // logic and reserved operations preserve C
        case (op)
            3'd0, 3'd1, 3'd2: begin // ADD, ADC, SUB/CMP
                result = sum;
                c = carry_out;
            end
            3'd3: result = a & b;
            3'd4: result = a | b;
            3'd5: result = a ^ b;
            default: result = a; // reserved, decode must reject
        endcase
    end
    assign z = (result == 8'h00);
endmodule
