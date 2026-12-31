#!/usr/bin/env python3
"""Run the CPU's test programs on the routed netlist, in step with the RTL and without delays.

    python3 hardware/asic/gate_check.py build/asic-cpu
    python3 hardware/asic/gate_check.py build/asic-cpu firmware/atom.asm build/atom.vcd
"""
import os, random, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from events_integration import random_program
from tests.rtl_equivalence import iverilog, workloads, write_rom
from tools.assemble import assemble

def core(block, out, flat=True):
    """The netlist with the logic function of each cell, taken from its Liberty file."""
    source = out / "physical.v"  # Fillers, wells and antenna diodes have no logic function.
    netlist = block / "routed.v"
    if not netlist.exists(): netlist = block / "netlist.v"
    text = netlist.read_text()
    source.write_text("".join(s + ";" for s in text.split(";")[:-1] if not any(f"sky130_fd_sc_hd__{c}" in s for c in ("tapv", "decap", "fill", "diode"))) + text.split(";")[-1])
    subprocess.run(["yosys", "-q", "-p", f"read_liberty -ignore_miss_func {block}/cells.lib; read_verilog -overwrite {ROOT}/hardware/asic/clock_gate.v {source}; hierarchy -check -top nexo8_cpu; proc; {"flatten; opt_clean -purge; " if flat else ""}rename nexo8_cpu nexo8_gates; write_verilog -noattr {out}/core.v"], check=True)
    return out / "core.v"

def bench(folder, name, gates):
    program = folder / f"{name}.vvp"
    iverilog(name, program, "-s", "tb_gates", f"-DBENCH={name}", gates, "rtl/alu.sv", "rtl/cpu.sv", f"rtl/{name}.sv", "hardware/asic/tb_gates.sv")
    return program

def run(program, rom, *options):
    """Clock edges in step."""
    done = subprocess.run(["vvp", str(program), f"+ROM={rom}", *options], capture_output=True, text=True)
    steps = re.search(r"STEPS (\d+)", done.stdout)
    if done.returncode or not steps: raise SystemExit(f"{rom} {options}: {done.stdout[-300:]}{done.stderr[-300:]}")
    return int(steps[1])

def main():
    block = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(os.cpu_count()) as pool:
        folder = Path(folder)
        if len(sys.argv) == 4:  # How often each net changes. No glitches: zero delay.
            write_rom(folder / "rom.hex", assemble((ROOT / sys.argv[2]).read_text()))
            steps = run(bench(folder, "tb_cpu", core(block, folder, flat=False)), folder / "rom.hex", f"+VCD={Path(sys.argv[3]).resolve()}", "+STOP=20000")
            return print(f"{sys.argv[2]}: {steps} cycles of 10 ns in {sys.argv[3]}")
        gates, jobs = core(block, folder), []
        plain, events = (bench(folder, name, gates) for name in ("tb_cpu", "tb_cpu_irq"))
        for n, (name, rom, _) in enumerate(workloads()):
            write_rom(folder / f"{name}.hex", rom)
            jobs += [(plain, folder / f"{name}.hex", f"+WAIT={wait}", f"+SEED={n + 1}") for wait in (0, 3)]
        for seed in range(1, 201):
            write_rom(folder / f"random{seed}.hex", random_program(random.Random(seed), seed % 2))
            jobs.append((events, folder / f"random{seed}.hex", f"+SEED={seed}"))
        steps = sum(pool.map(lambda job: run(*job), jobs))
    print(f"PASS: {len(jobs)} programs, 200 of them with interrupts at random times: the gates equal the RTL in {steps} cycles")

if __name__ == "__main__": main()
