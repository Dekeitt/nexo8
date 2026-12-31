`timescale 1ns/1ps
// The M1 ALU, kept only as the reference for tests/formal.sh. Not synthesised.
module alu_reference (
    input  logic [7:0] a, b,
    input  logic [2:0] op,
    input  logic       cin,
    output logic [7:0] result,
    output logic       z, c
);
    logic [8:0] wide;
    always_comb begin
        wide = 9'h000;
        result = 8'h00;
        c = cin;
        case (op)
            3'd0: begin // ADD
                wide = {1'b0, a} + {1'b0, b};
                {c, result} = wide;
            end
            3'd1: begin // ADC
                wide = {1'b0, a} + {1'b0, b} + {8'h00, cin};
                {c, result} = wide;
            end
            3'd2: begin // SUB/CMP
                result = a - b;
                c = (a >= b); // no borrow
            end
            3'd3: result = a & b;
            3'd4: result = a | b;
            3'd5: result = a ^ b;
            default: result = a; // reserved, decode must reject
        endcase
        z = (result == 8'h00);
    end
endmodule
