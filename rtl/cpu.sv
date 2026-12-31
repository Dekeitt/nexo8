`timescale 1ns/1ps

// Nexo8 v0.1, original in-order multicycle reference implementation.
// One outstanding memory transaction. Acceptance = valid && ready at a rising edge.
// The address, write qualifier and write data remain stable under backpressure.
module nexo8_cpu (
    input  logic        clk, rst, event_pending,
    output wire         sleeping,
    output logic        irq_enabled, irq_active,
    output logic        bus_valid, bus_write,
    output logic [15:0] bus_addr,
    output logic [7:0]  bus_wdata,
    input  logic        bus_ready, bus_error,
    input  logic [7:0]  bus_rdata,
    output logic        halted, faulted,
    output logic [2:0]  fault_code,
    // Optional architectural observation ports; no feedback into the datapath.
    output logic        retire_valid,
    output logic [15:0] retire_pc,
    output logic [7:0]  retire_opcode,
    output logic [15:0] pc, sp,
    output logic [7:0]  a, x,
    output logic        z, c
);
    localparam logic [2:0] F_BUS = 3'd1, F_OPCODE = 3'd2,
                           F_OVERFLOW = 3'd3, F_UNDERFLOW = 3'd4;
    localparam logic [15:0] STACK_LOW = 16'h2000, STACK_TOP = 16'h4000;
    typedef enum logic [3:0] {
        FETCH, IMM8, IMM16_LO, IMM16_HI, EXEC,
        MEM_READ, MEM_WRITE, PUSH_A, POP_A,
        CALL_HI, CALL_LO, RET_LO, RET_HI, STOP, SLEEP, IRQ_ENTRY
    } state_t;
    state_t state;
    logic [15:0] instruction_pc, operand;
    logic [7:0] opcode, ret_low;
    logic [15:0] effective_addr;
    logic [2:0] alu_op;
    logic [7:0] alu_result;
    logic alu_z, alu_c;
    logic accepted;
    // One non-nesting hardware shadow context. No stack memory access on entry.
    logic [15:0] saved_pc;
    logic [7:0] saved_a, saved_x;
    logic saved_z, saved_c;
    localparam logic [15:0] IRQ_VECTOR = 16'h000f;
    wire take_irq = irq_enabled && !irq_active && event_pending;
    assign sleeping = state == SLEEP;

    // 0/1/2 = operand bytes; 3 = illegal opcode.
    function automatic logic [1:0] operand_bytes(input logic [7:0] op);
        case (op)
            8'h00, 8'h01, 8'h02, 8'h03, 8'h04, 8'h05, 8'h14, 8'h17, 8'h18,
            8'h36, 8'h37, 8'h38: operand_bytes = 2'd0;
            8'h10, 8'h13, 8'h20, 8'h21, 8'h22,
            8'h23, 8'h24, 8'h25, 8'h26: operand_bytes = 2'd1;
            8'h11, 8'h12, 8'h15, 8'h16, 8'h30, 8'h31,
            8'h32, 8'h33, 8'h34, 8'h35: operand_bytes = 2'd2;
            default: operand_bytes = 2'd3;
        endcase
    endfunction

    assign accepted = bus_valid && bus_ready;
    assign effective_addr = (opcode == 8'h15 || opcode == 8'h16)
        ? operand + {8'h00, x} : operand;

    always_comb begin
        case (opcode)
            8'h20: alu_op = 3'd0; // ADD
            8'h26: alu_op = 3'd1; // ADC
            8'h21, 8'h25: alu_op = 3'd2; // SUB, CMP
            8'h22: alu_op = 3'd3;
            8'h23: alu_op = 3'd4;
            8'h24: alu_op = 3'd5;
            default: alu_op = 3'd7;
        endcase
    end
    nexo8_alu alu(.a(a), .b(operand[7:0]), .op(alu_op), .cin(c),
                  .result(alu_result), .z(alu_z), .c(alu_c));

    // Bus outputs depend only on registered state. No combinational path from
    // ready/rdata/error to valid or address. Reset cancels unaccepted requests.
    always_comb begin
        bus_valid = 1'b0;
        bus_write = 1'b0;
        bus_addr = 16'h0000;
        bus_wdata = 8'h00;
        if (!rst) begin
            case (state)
                FETCH, IMM8, IMM16_LO, IMM16_HI: begin
                    bus_valid = 1'b1;
                    bus_addr = pc;
                end
                MEM_READ, MEM_WRITE: begin
                    bus_valid = 1'b1;
                    bus_addr = effective_addr;
                    bus_write = (state == MEM_WRITE);
                    if (state == MEM_WRITE) bus_wdata = a;
                end
                PUSH_A, CALL_HI, CALL_LO: begin
                    bus_valid = 1'b1;
                    bus_write = 1'b1;
                    bus_addr = sp - 16'd1;
                    case (state)
                        CALL_HI: bus_wdata = pc[15:8];
                        CALL_LO: bus_wdata = pc[7:0];
                        default: bus_wdata = a;
                    endcase
                end
                POP_A, RET_LO, RET_HI: begin
                    bus_valid = 1'b1;
                    bus_addr = sp;
                end
                default: begin end
            endcase
        end
    end

    // Only the owning sequential process writes architectural state.
    // These tasks express identical nonblocking assignments at retire/fault.
    task automatic finish_instruction;
        begin
            retire_valid <= 1'b1;
            retire_pc <= instruction_pc;
            retire_opcode <= opcode;
            if (take_irq) state <= IRQ_ENTRY; else state <= FETCH;
        end
    endtask
    task automatic raise_fault(input logic [2:0] reason);
        begin
            faulted <= 1'b1;
            fault_code <= reason;
            state <= STOP;
        end
    endtask

    always_ff @(posedge clk) begin
        if (rst) begin
            state <= FETCH;
            a <= 8'h00; x <= 8'h00;
            pc <= 16'h0000; sp <= STACK_TOP;
            z <= 1'b0; c <= 1'b0;
            opcode <= 8'h00; operand <= 16'h0000;
            instruction_pc <= 16'h0000; ret_low <= 8'h00;
            halted <= 1'b0; faulted <= 1'b0; fault_code <= 3'd0;
            retire_valid <= 1'b0; retire_pc <= 16'h0000;
            retire_opcode <= 8'h00;
            irq_enabled <= 0; irq_active <= 0;
            saved_pc <= 0; saved_a <= 0; saved_x <= 0; saved_z <= 0; saved_c <= 0;
        end else begin
            retire_valid <= 1'b0;
            // A failed transaction has no transfer side effect. Prior accepted
            // transactions (e.g. first stack byte) are not rolled back.
            if (accepted && bus_error) begin
                raise_fault(F_BUS);
            end else begin
                case (state)
                    FETCH: if (accepted) begin
                        opcode <= bus_rdata;
                        instruction_pc <= pc;
                        pc <= pc + 16'd1;
                        case (operand_bytes(bus_rdata))
                            2'd0: state <= EXEC;
                            2'd1: state <= IMM8;
                            2'd2: state <= IMM16_LO;
                            default: raise_fault(F_OPCODE);
                        endcase
                    end
                    IMM8: if (accepted) begin
                        operand <= {8'h00, bus_rdata};
                        pc <= pc + 16'd1;
                        state <= EXEC;
                    end
                    IMM16_LO: if (accepted) begin
                        operand[7:0] <= bus_rdata;
                        pc <= pc + 16'd1;
                        state <= IMM16_HI;
                    end
                    IMM16_HI: if (accepted) begin
                        operand[15:8] <= bus_rdata;
                        pc <= pc + 16'd1;
                        state <= EXEC;
                    end
                    EXEC: begin
                        case (opcode)
                            8'h00: finish_instruction(); // NOP
                            8'h01: begin
                                finish_instruction();
                                halted <= 1'b1;
                                state <= STOP;
                            end
                            8'h02: begin // WFE retires once; wake without IRQ if IE=0.
                                finish_instruction();
                                state <= SLEEP;
                            end
                            8'h03: begin // EI; no nesting even if handler executes EI.
                                finish_instruction();
                                if (!irq_active) begin
                                    irq_enabled <= 1;
                                    if (event_pending) state <= IRQ_ENTRY; else state <= FETCH;
                                end
                            end
                            8'h04: begin // DI must win over a pending request.
                                irq_enabled <= 0;
                                finish_instruction(); state <= FETCH;
                            end
                            8'h05: begin // IRET only valid in a handler.
                                if (!irq_active) raise_fault(F_OPCODE);
                                else begin
                                    pc <= saved_pc; a <= saved_a; x <= saved_x;
                                    z <= saved_z; c <= saved_c;
                                    irq_active <= 0; irq_enabled <= 1;
                                    finish_instruction(); state <= FETCH;
                                end
                            end
                            8'h10: begin // LDI
                                a <= operand[7:0]; z <= (operand[7:0] == 8'h00);
                                finish_instruction();
                            end
                            8'h13: begin // LDX
                                x <= operand[7:0]; z <= (operand[7:0] == 8'h00);
                                finish_instruction();
                            end
                            8'h14: begin // INX
                                x <= x + 8'd1; z <= (x == 8'hff);
                                finish_instruction();
                            end
                            8'h17: begin
                                x <= a; z <= (a == 8'h00);
                                finish_instruction();
                            end
                            8'h18: begin
                                a <= x; z <= (x == 8'h00);
                                finish_instruction();
                            end
                            8'h11, 8'h15: state <= MEM_READ;
                            8'h12, 8'h16: state <= MEM_WRITE;
                            8'h20, 8'h21, 8'h22, 8'h23, 8'h24, 8'h26: begin
                                a <= alu_result; z <= alu_z; c <= alu_c;
                                finish_instruction();
                            end
                            8'h25: begin // CMP, discard ALU result
                                z <= alu_z; c <= alu_c;
                                finish_instruction();
                            end
                            8'h30, 8'h31, 8'h32, 8'h33, 8'h34: begin
                                if (opcode == 8'h30 ||
                                    (opcode == 8'h31 && z) ||
                                    (opcode == 8'h32 && !z) ||
                                    (opcode == 8'h33 && c) ||
                                    (opcode == 8'h34 && !c))
                                    pc <= operand;
                                finish_instruction();
                            end
                            8'h35: begin
                                if (sp < STACK_LOW + 16'd2 || sp > STACK_TOP)
                                    raise_fault(F_OVERFLOW);
                                else state <= CALL_HI;
                            end
                            8'h36: begin
                                if (sp < STACK_LOW || sp > STACK_TOP - 16'd2)
                                    raise_fault(F_UNDERFLOW);
                                else state <= RET_LO;
                            end
                            8'h37: begin
                                if (sp <= STACK_LOW || sp > STACK_TOP)
                                    raise_fault(F_OVERFLOW);
                                else state <= PUSH_A;
                            end
                            8'h38: begin
                                if (sp < STACK_LOW || sp >= STACK_TOP)
                                    raise_fault(F_UNDERFLOW);
                                else state <= POP_A;
                            end
                            default: raise_fault(F_OPCODE);
                        endcase
                    end
                    MEM_READ: if (accepted) begin
                        a <= bus_rdata; z <= (bus_rdata == 8'h00);
                        finish_instruction();
                    end
                    MEM_WRITE: if (accepted) finish_instruction();
                    PUSH_A: if (accepted) begin
                        sp <= sp - 16'd1;
                        finish_instruction();
                    end
                    POP_A: if (accepted) begin
                        a <= bus_rdata; z <= (bus_rdata == 8'h00);
                        sp <= sp + 16'd1;
                        finish_instruction();
                    end
                    CALL_HI: if (accepted) begin
                        sp <= sp - 16'd1; state <= CALL_LO;
                    end
                    CALL_LO: if (accepted) begin
                        sp <= sp - 16'd1; pc <= operand;
                        finish_instruction();
                    end
                    RET_LO: if (accepted) begin
                        ret_low <= bus_rdata; sp <= sp + 16'd1; state <= RET_HI;
                    end
                    RET_HI: if (accepted) begin
                        sp <= sp + 16'd1; pc <= {bus_rdata, ret_low};
                        finish_instruction();
                    end
                    SLEEP: if (event_pending) begin
                        if (take_irq) state <= IRQ_ENTRY; else state <= FETCH;
                    end
                    IRQ_ENTRY: begin
                        // All effects of the preceding instruction have committed.
                        saved_pc <= pc; saved_a <= a; saved_x <= x;
                        saved_z <= z; saved_c <= c;
                        pc <= IRQ_VECTOR; irq_enabled <= 0; irq_active <= 1;
                        state <= FETCH;
                    end
                    STOP: begin end
                    default: raise_fault(F_OPCODE);
                endcase
            end
        end
    end
endmodule
