#!/usr/bin/env python3
"""Run the CPU's differential programs on the routed netlist, cell by cell, without delays.

    python3 hardware/asic/gate_check.py build/asic-cpu
    python3 hardware/asic/gate_check.py build/asic-cpu firmware/atom.asm build/atom.vcd
"""
import os, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.rtl_equivalence import build, compare, iverilog, reference, simulate, workloads, write_rom
from tools.assemble import assemble

def core(block, out, netlist="routed.v", flat=True):
    """The netlist with the logic function of each cell, taken from its Liberty file."""
    source = out / "physical.v"  # Fillers, wells and antenna diodes have no logic function.
    text = (block / netlist).read_text()
    source.write_text("".join(s + ";" for s in text.split(";")[:-1] if not any(f"sky130_fd_sc_hd__{c}" in s for c in ("tapv", "decap", "fill", "diode"))) + text.split(";")[-1])
    subprocess.run(["yosys", "-q", "-p", f"read_liberty -ignore_miss_func {block}/cells.lib; read_verilog -overwrite {source}; hierarchy -check -top nexo8_cpu; {"flatten; opt_clean -purge; " if flat else ""}write_verilog -noattr {out}/core.v"], check=True)
    return out / "core.v"

def activity(block, program, vcd):
    """Run a program on the gates and write down how often each net changes. No glitches: zero delay."""
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder); rom = assemble((ROOT / program).read_text())
        write_rom(folder / "rom.hex", rom)
        (folder / "dump.v").write_text(f'`timescale 1ns/1ps\nmodule dump; initial begin $dumpfile("{vcd}"); #22 $dumpvars(2, tb_cpu.dut); end endmodule\n')
        iverilog("tb_cpu", folder / "a.vvp", "-s", "dump", core(block, folder, flat=False), folder / "dump.v", "rtl/tb_cpu.sv")
        stats = simulate(folder / "a.vvp", folder / "rom.hex", 0, 1)[1]
    print(f"{program}: {stats[0]} cycles, {stats[1]} instructions, one cycle is 10 ns in {vcd}")

def main():
    block = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 4: return activity(block, sys.argv[2], Path(sys.argv[3]).resolve())
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder); bench = build(folder, (core(block, folder),))
        def run(job):
            n, (name, rom, _) = job
            write_rom(folder / f"{name}.hex", rom); expected, cpu, _ = reference(rom)
            for wait in (0, 3):
                actual, stats = simulate(bench, folder / f"{name}.hex", wait, n + 1)
                compare(f"{name} wait={wait}", expected, actual)
                assert stats[1] == cpu.retired and stats[5] == 0, name
            return cpu.retired
        with ThreadPoolExecutor(os.cpu_count()) as pool: retired = list(pool.map(run, enumerate(workloads())))
    print(f"PASS: {2 * len(retired)} programs on the routed gates, {2 * sum(retired)} instructions")

if __name__ == "__main__": main()
