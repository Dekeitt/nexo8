#!/bin/sh
# Formal checks with Yosys' built-in SAT solver. Usage: tests/formal.sh
set -eu
cd "$(dirname "$0")/.."
# M1's ALU, whose operations were written independently, is the ALU's reference.
yosys -q -p "read_verilog -sv tests/alu_reference.sv rtl/alu.sv; prep;
    miter -equiv -make_outputs -flatten alu_reference nexo8_alu m;
    hierarchy -top m; proc; opt; sat -verify -prove trigger 0 m"
echo "PROVED: ALU equals its reference for every input"
yosys -q -p "read_verilog -sv -formal -DFORMAL rtl/alu.sv rtl/cpu.sv;
    prep -flatten -top nexo8_cpu; async2sync; memory_map; opt;
    sat -verify -prove-asserts -tempinduct -maxsteps 3 -seq 1 nexo8_cpu"
echo "PROVED: CPU stack, address and handshake invariants"
