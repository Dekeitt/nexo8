`timescale 1ns/1ps

// Nexo8 ISA v0.5, in-order core whose execute step overlaps the next opcode fetch.
// The bus is never idle: without wait states an instruction takes exactly as many
// cycles as it makes transfers, except that interrupt entry and return each take one
// cycle without a transfer, and WFE waits off the bus. That needs no speculation, so there is nothing to
// flush, and no forwarding: during an opcode fetch only TXS reads A, X, Z or C.
// One outstanding memory transaction. Acceptance = valid && ready at a rising edge.
// The address, write qualifier and write data remain stable under backpressure.
module nexo8_cpu (
    input  logic        clk, rst, event_pending,
    output wire         sleeping,
    output wire         quiet, // no register but retire_valid will change at the next edge
    output logic        irq_enabled, irq_active,
    output logic        bus_valid, bus_write,
    output logic [15:0] bus_addr,
    output logic [7:0]  bus_wdata,
    input  logic        bus_ready, bus_error,
    input  logic [7:0]  bus_rdata,
    output logic        halted, faulted,
    output logic [2:0]  fault_code,
    // Optional architectural observation ports; no feedback into the datapath.
    // An instruction retires on the edge that accepts its last byte; from then on
    // they show its result, even if it is still being computed. Left unconnected,
    // synthesis removes them.
    output logic        retire_valid,
    output logic [15:0] retire_pc,
    output logic [7:0]  retire_opcode,
    output logic [15:0] pc, sp,
    output logic [7:0]  a, x,
    output logic        z, c
);
    localparam logic [2:0] F_BUS = 3'd1, F_OPCODE = 3'd2,
                           F_OVERFLOW = 3'd3, F_UNDERFLOW = 3'd4;
    localparam logic [2:0] ALU_ADD = 3'd0, ALU_ADC = 3'd1, ALU_SUB = 3'd2,
                           ALU_OR = 3'd4;
    typedef enum logic [4:0] {
        FETCH, IMM8, IMM16_LO, IMM16_HI,
        PTR_LO, PTR_HI, MEM_READ, MEM_WRITE, PUSH_A, POP_A,
        CALL_HI, CALL_LO, RET_LO, RET_HI,
        SLEEP, IRQ_ENTRY, IRQ_RETURN, STOP
    } state_t;
    state_t state;
    logic [7:0] opcode;
    logic [15:0] operand;
    logic executing;           // first cycle after the last byte of an operation
    logic [7:0] a_reg, x_reg;
    logic z_reg, c_reg;
    logic [15:0] instruction_pc;
    logic accepted;
    assign accepted = bus_valid && bus_ready;
    // One non-nesting hardware shadow context. No stack memory access on entry.
    localparam logic [15:0] IRQ_VECTOR = 16'h000f;
    logic [15:0] saved_pc;
    logic [7:0] saved_a, saved_x;
    logic saved_z, saved_c;
    logic take_irq;
    assign take_irq = irq_enabled && event_pending; // never enabled in a handler
    assign sleeping = state == SLEEP;
    assign quiet = !rst && (state == STOP || sleeping && !event_pending);

    // 0/1/2 = operand bytes; 3 = illegal opcode.
    function automatic logic [1:0] operand_bytes(input logic [7:0] op);
        case (op)
            8'h00, 8'h01, 8'h02, 8'h03, 8'h04, 8'h05, 8'h06, 8'h14, 8'h17, 8'h18, 8'h19,
            8'h36, 8'h37, 8'h38: operand_bytes = 2'd0;
            8'h10, 8'h13, 8'h20, 8'h21, 8'h22,
            8'h23, 8'h24, 8'h25, 8'h26,
            8'h51, 8'h52, 8'h59, 8'h5a, 8'h5d, 8'h5e, 8'h68, 8'h69, 8'h6a, 8'h6b, 8'h6c, 8'h6d, 8'h6e,
            8'h70, 8'h71, 8'h72, 8'h73, 8'h74: operand_bytes = 2'd1;
            8'h11, 8'h12, 8'h15, 8'h16,
            8'h28, 8'h29, 8'h2a, 8'h2b, 8'h2c, 8'h2d, 8'h2e, 8'h30, 8'h31,
            8'h32, 8'h33, 8'h34, 8'h35: operand_bytes = 2'd2;
            default: operand_bytes = 2'd3;
        endcase
    endfunction

    // Bit 6 marks the short form, with one byte of address. The rest of the opcode is
    // the same, and an undefined one never gets past FETCH, so the bit is ignored
    // wherever the operation itself is decoded. 59, 5A, 5D and 5E are 11, 12, 15 and 16
    // with the address read from the data page: bit 3 tells them apart from 51 and 52, and
    // the short bit tells 59 from TSX.
    logic short_form;
    logic [5:0] op;
    logic pointer, indexed;
    assign short_form = opcode[6];
    assign op = opcode[5:0];
    assign pointer = op[5:3] == 3'b011;            // in a short form
    assign indexed = op[5:4] == 2'b01 && (op[2:0] == 3'd5 || op[2:0] == 3'd6);

    // The stack holds 0..8192 free bytes. SP starts at 4000, only checked
    // instructions move it, and TXS sets it to 3Fxx, so 14 bits describe every reachable value and the
    // limit checks need no 16-bit comparison.
    logic [13:0] stack_free, stack_step;
    logic popping;
    assign sp = {1'b0, stack_free[13], ~stack_free[13], stack_free[12:0]};
    assign popping = state == POP_A || state == RET_LO || state == RET_HI;
    // +1 after a pop; -1 is the address of the first pushed byte, and -2 that of
    // the second one, computed while the first is still on the bus.
    assign stack_step = stack_free + (popping ? 14'd1
                                      : state == CALL_HI ? -14'd2 : -14'd1);

    // The ALU works from registers only, never from the byte on the bus. While
    // executing it produces the value for A or X; otherwise it adds the index to
    // the low address byte.
    logic [7:0] alu_a, alu_b, alu_result;
    logic [2:0] alu_op;
    logic alu_cin, alu_z, alu_c;
    always_comb begin
        alu_a = 8'h00;
        alu_b = operand[7:0];
        alu_op = ALU_ADD;
        alu_cin = c_reg;
        if (!executing) begin
            if (indexed) alu_a = x_reg;
        end else casez (op) // 2x: immediate or, with bit 3, from memory
            6'h14: begin // INX = X + 0 + 1
                alu_a = x_reg; alu_b = 8'h00; alu_op = ALU_ADC; alu_cin = 1'b1;
            end
            6'h17: begin alu_a = a_reg; alu_b = 8'h00; end
            6'h18: begin alu_a = x_reg; alu_b = 8'h00; end
            6'h19: if (!short_form) begin alu_a = sp[7:0]; alu_b = 8'h00; end
            6'b10_?000: alu_a = a_reg;
            6'b10_?110: begin alu_a = a_reg; alu_op = ALU_ADC; end
            6'b10_?001, 6'b10_?101: begin alu_a = a_reg; alu_op = ALU_SUB; end
            6'b10_?010: begin alu_a = a_reg; alu_op = 3'd3; end
            6'b10_?011: begin alu_a = a_reg; alu_op = ALU_OR; end
            6'b10_?100: begin alu_a = a_reg; alu_op = 3'd5; end
            default: begin end // LDI, LDX, LDA, LDAX, POP: 0 + operand
        endcase
    end
    nexo8_alu alu(.a(alu_a), .b(alu_b), .op(alu_op), .cin(alu_cin),
                  .result(alu_result), .z(alu_z), .c(alu_c));

    logic write_a, write_x, write_c;
    assign write_x = executing && (op == 6'h13 || op == 6'h14 || op == 6'h17 ||
                                   op == 6'h19 && !short_form);
    assign write_a = executing && !write_x &&
                     !(op[5] && op[2:0] == 3'd5); // CMP and CMPM discard
    assign write_c = executing && op[5:4] == 2'b10;
    assign a = write_a ? alu_result : a_reg;
    assign x = write_x ? alu_result : x_reg;
    assign z = executing ? alu_z : z_reg;
    assign c = write_c ? alu_c : c_reg;

    logic taken;
    always_comb begin
        case (op)
            6'h30: taken = 1'b1;
            6'h31: taken = z_reg;
            6'h32: taken = !z_reg;
            6'h33: taken = c_reg;
            6'h34: taken = !c_reg;
            default: taken = 1'b0;
        endcase
    end

    // The address of the next transfer is chosen on the edge that accepts the
    // current one and held in a register, so no arithmetic precedes the bus.
    logic fetching, memory_op;
    logic redirect;            // it is not the one after the PC
    logic [15:0] pc_step, target, short_target, next_addr;
    assign fetching = state == FETCH || state == IMM8 ||
                      state == IMM16_LO || state == IMM16_HI;
    assign memory_op = op[5:4] != 2'b11;         // among those with an address
    assign pc_step = pc + {15'd0, fetching};
    // Jump, call, return or data address; only an indexed one can carry.
    assign target = {(state == CALL_LO ? operand[15:8] : bus_rdata) + {7'd0, alu_c},
                     alu_result};
    // No addition here either: the low byte comes straight from the bus. The page of
    // a jump is that of its operand, whose address is the PC.
    assign short_target = {memory_op ? 8'h20 : pc[15:8], bus_rdata};
    always_comb begin
        next_addr = pc_step;
        redirect = 1'b1;
        case (state)
            FETCH: // 36 RET, 37 PUSH, 38 POP; illegal opcodes stop the core
                if (bus_rdata[5:4] == 2'b11 && (bus_rdata[3] || &bus_rdata[2:1]))
                    next_addr = bus_rdata[0] ? {3'b001, stack_step[12:0]} : sp;
                else redirect = 1'b0;
            IMM8:
                if (short_form && (memory_op || taken)) next_addr = short_target;
                else redirect = 1'b0;
            IMM16_LO: redirect = 1'b0;
            PTR_LO: next_addr = {8'h20, bus_addr[7:1], 1'b1}; // no carry: it starts even
            PTR_HI: next_addr = target;
            IMM16_HI:
                if (memory_op || taken) next_addr = target;
                else if (opcode == 8'h35) next_addr = {3'b001, stack_step[12:0]};
                else redirect = 1'b0;
            CALL_HI, RET_LO: next_addr = {3'b001, stack_step[12:0]};
            CALL_LO, RET_HI: next_addr = target;
            default: begin end
        endcase
    end

    // Bus outputs depend only on registered state. No combinational path from
    // ready/rdata/error to valid or address. Reset cancels unaccepted requests.
    logic off_bus;
    assign off_bus = state == SLEEP || state == IRQ_ENTRY ||
                     state == IRQ_RETURN || state == STOP;
    assign bus_valid = !rst && !off_bus;
    always_comb begin
        bus_write = !rst;
        case (state)
            MEM_WRITE, PUSH_A: bus_wdata = a_reg;
            CALL_HI: bus_wdata = pc[15:8];
            CALL_LO: bus_wdata = pc[7:0];
            default: begin // A may change during a stalled fetch; keep it off the bus
                bus_write = 1'b0;
                bus_wdata = 8'h00;
            end
        endcase
    end

    task automatic finish_instruction;
        begin
            retire_valid <= 1'b1;
            retire_pc <= (state == FETCH) ? pc : instruction_pc;
            retire_opcode <= (state == FETCH) ? bus_rdata : opcode;
            state <= take_irq ? IRQ_ENTRY : FETCH;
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
            a_reg <= 8'h00; x_reg <= 8'h00; executing <= 1'b0;
            pc <= 16'h0000; bus_addr <= 16'h0000; stack_free <= 14'h2000;
            z_reg <= 1'b0; c_reg <= 1'b0;
            opcode <= 8'h00; operand <= 16'h0000;
            instruction_pc <= 16'h0000;
            halted <= 1'b0; faulted <= 1'b0; fault_code <= 3'd0;
            retire_valid <= 1'b0; retire_pc <= 16'h0000;
            retire_opcode <= 8'h00;
            irq_enabled <= 1'b0; irq_active <= 1'b0;
            saved_pc <= 16'h0000; saved_a <= 8'h00; saved_x <= 8'h00;
            saved_z <= 1'b0; saved_c <= 1'b0;
        end else begin
            retire_valid <= 1'b0;
            executing <= 1'b0;
            // Written so that every register has a condition to change: in a chip, those
            // that do not change get no clock.
            if (write_a || state == IRQ_RETURN)
                a_reg <= state == IRQ_RETURN ? saved_a : alu_result;
            if (write_x || state == IRQ_RETURN)
                x_reg <= state == IRQ_RETURN ? saved_x : alu_result;
            if (executing) z_reg <= alu_z;
            if (write_c) c_reg <= alu_c;
            // A failed transaction has no transfer side effect. Prior accepted
            // transactions (e.g. first stack byte) are not rolled back.
            if (accepted && bus_error) begin
                raise_fault(F_BUS);
            end else if (accepted) begin
                // Most transfers follow the previous one within its page.
                bus_addr[7:0] <= next_addr[7:0];
                if (redirect || &pc[7:0]) bus_addr[15:8] <= next_addr[15:8];
                if (fetching) pc[7:0] <= pc_step[7:0];
                if (fetching && &pc[7:0]) pc[15:8] <= pc_step[15:8];
                if (state == IMM16_HI) operand[15:8] <= bus_rdata;
                else if (state != FETCH && !bus_write) operand[7:0] <= bus_rdata;
                case (state)
                    FETCH: begin
                        opcode <= bus_rdata;
                        instruction_pc <= pc;
                        case (operand_bytes(bus_rdata))
                            2'd1: state <= IMM8;
                            2'd2: state <= IMM16_LO;
                            2'd3: raise_fault(F_OPCODE);
                            default: case (bus_rdata)
                                8'h36: // RET needs both bytes before any access
                                    if (stack_free[13] || &stack_free[12:0])
                                        raise_fault(F_UNDERFLOW);
                                    else state <= RET_LO;
                                8'h37:
                                    if (stack_free == 14'h0000)
                                        raise_fault(F_OVERFLOW);
                                    else state <= PUSH_A;
                                8'h38:
                                    if (stack_free[13]) raise_fault(F_UNDERFLOW);
                                    else state <= POP_A;
                                8'h05: // IRET, only valid in a handler
                                    if (!irq_active) raise_fault(F_OPCODE);
                                    else state <= IRQ_RETURN;
                                default: begin // NOP, HLT, WFE, EI, DI, TXS, INX, TAX, TXA, TSX
                                    finish_instruction();
                                    case (bus_rdata)
                                        8'h01: begin
                                            halted <= 1'b1;
                                            state <= STOP;
                                        end
                                        8'h02: state <= SLEEP;
                                        8'h03: if (!irq_active) begin // no nesting
                                            irq_enabled <= 1'b1;
                                            if (event_pending) state <= IRQ_ENTRY;
                                        end
                                        8'h04: begin // wins over a pending request
                                            irq_enabled <= 1'b0;
                                            state <= FETCH;
                                        end
                                        // The one use of a result still being computed.
                                        8'h06: stack_free <= {6'b011111, x};
                                        default: begin end
                                    endcase
                                    executing <= bus_rdata[4]; // INX, TAX, TXA, TSX
                                end
                            endcase
                        endcase
                    end
                    IMM8:
                        if (!short_form) begin
                            executing <= 1'b1;
                            finish_instruction();
                        end else if (memory_op)
                            state <= pointer ? PTR_LO : op == 6'h12 ? MEM_WRITE : MEM_READ;
                        else begin
                            if (taken) pc <= short_target;
                            finish_instruction();
                        end
                    MEM_READ: begin
                        executing <= 1'b1;
                        finish_instruction();
                    end
                    PTR_LO: state <= PTR_HI;
                    PTR_HI: state <= op[1] ? MEM_WRITE : MEM_READ;
                    IMM16_LO: state <= IMM16_HI;
                    IMM16_HI: case (opcode)
                        8'h11, 8'h15, 8'h28, 8'h29, 8'h2a, 8'h2b,
                        8'h2c, 8'h2d, 8'h2e: state <= MEM_READ;
                        8'h12, 8'h16: state <= MEM_WRITE;
                        8'h35: // CALL needs room for both bytes
                            if (stack_free[13:1] == 13'h0000) raise_fault(F_OVERFLOW);
                            else state <= CALL_HI;
                        default: begin
                            if (taken) pc <= target;
                            finish_instruction();
                        end
                    endcase
                    MEM_WRITE: finish_instruction();
                    PUSH_A: begin
                        stack_free <= {1'b0, bus_addr[12:0]};
                        finish_instruction();
                    end
                    POP_A: begin
                        stack_free <= stack_step;
                        executing <= 1'b1;
                        finish_instruction();
                    end
                    CALL_HI: begin
                        stack_free <= {1'b0, bus_addr[12:0]}; state <= CALL_LO;
                    end
                    CALL_LO: begin
                        stack_free <= {1'b0, bus_addr[12:0]}; pc <= target;
                        finish_instruction();
                    end
                    RET_LO: begin
                        stack_free <= stack_step;
                        state <= RET_HI;
                    end
                    RET_HI: begin
                        stack_free <= stack_step;
                        pc <= target;
                        finish_instruction();
                    end
                    default: raise_fault(F_OPCODE);
                endcase
            end else case (state)
                // An event wakes the core even with interrupts disabled.
                SLEEP: if (event_pending) state <= take_irq ? IRQ_ENTRY : FETCH;
                IRQ_ENTRY: begin
                    // The interrupted instruction may still be executing: save
                    // its result, not the registers it is about to update.
                    saved_pc <= pc; saved_a <= a; saved_x <= x;
                    saved_z <= z; saved_c <= c;
                    pc <= IRQ_VECTOR; bus_addr <= IRQ_VECTOR;
                    irq_enabled <= 1'b0; irq_active <= 1'b1;
                    state <= FETCH;
                end
                IRQ_RETURN: begin
                    pc <= saved_pc; bus_addr <= saved_pc;
                    z_reg <= saved_z; c_reg <= saved_c;
                    irq_enabled <= 1'b1; irq_active <= 1'b0;
                    // One more instruction retires before another interrupt.
                    finish_instruction();
                end
                default: begin end
            endcase
        end
    end

`ifdef FORMAL
    // Proved by induction from reset for any bus behaviour, so they hold
    // forever (tests/formal.sh). They justify the 14-bit stack counter and the
    // registered address, and show that a stalled request never changes.
    logic started = 1'b0, was_stalled = 1'b0, held_write;
    logic was_quiet = 1'b0;
    logic [15:0] held_addr;
    logic [174:0] held_registers;
    wire [174:0] registers = {state, opcode, operand, executing, a_reg, x_reg, z_reg, c_reg,
        saved_pc, saved_a, saved_x, saved_z, saved_c, stack_free, pc, bus_addr, irq_enabled,
        irq_active, halted, faulted, fault_code, retire_pc, retire_opcode, instruction_pc};
    logic [7:0] held_wdata;
    always_ff @(posedge clk) begin
        started <= started || rst;
        was_stalled <= !rst && bus_valid && !bus_ready;
        was_quiet <= quiet; held_registers <= registers;
        held_addr <= bus_addr; held_write <= bus_write; held_wdata <= bus_wdata;
    end
    always_comb if (started && !rst) begin
        assert (state <= STOP);
        if (was_quiet) assert (registers == held_registers);
        if (executing) assert (state == FETCH || state == IRQ_ENTRY);
        assert (!(irq_enabled && irq_active));
        if (state == IRQ_ENTRY) assert (!irq_active);
        if (state == IRQ_RETURN) assert (irq_active);
        assert (stack_free <= 14'h2000);
        assert (sp >= 16'h2000 && sp <= 16'h4000);
        if (fetching || state == SLEEP) assert (bus_addr == pc);
        if (state == IMM8) assert (operand_bytes(opcode) == 2'd1);
        if (state == PTR_LO || state == PTR_HI)
            assert (short_form && pointer && !bus_write && bus_addr[15:8] == 8'h20);
        if (state == PTR_HI) assert (bus_addr[0]);
        if (state == IMM16_LO || state == IMM16_HI)
            assert (operand_bytes(opcode) == 2'd2);
        if (state == PUSH_A || state == CALL_HI || state == CALL_LO) begin
            assert (stack_free != 14'd0 && bus_addr == sp - 16'd1);
            assert (bus_write && bus_addr[15:13] == 3'b001);
        end
        if (state == CALL_HI) assert (stack_free >= 14'd2);
        if (popping) begin
            assert (stack_free < 14'h2000 && bus_addr == sp && !bus_write);
        end
        if (state == RET_LO) assert (stack_free <= 14'h1ffe);
        assert ((state == STOP) == (halted || faulted));
        assert (bus_valid == !off_bus);
        if (was_stalled)
            assert (bus_valid && bus_addr == held_addr &&
                    bus_write == held_write && bus_wdata == held_wdata);
    end
`endif
endmodule
