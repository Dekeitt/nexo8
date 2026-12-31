#!/usr/bin/env python3
"""Run the CPU's test programs on the routed netlist, in step with the RTL and without delays.

    python3 hardware/asic/gate_check.py build/asic-cpu
    python3 hardware/asic/gate_check.py build/asic-cpu firmware/atom.asm build/atom.vcd

For the whole chip, NexoOS starts and shows a scene. It needs Verilator, and the ROM of the
netlist; `idle` or `scene` say what the VCD records.

    python3 hardware/asic/gate_check.py --chip build/asic-chip build/nexoos.hex [idle build/idle.vcd]
"""
import os, random, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from events_integration import random_program
from tests.rtl_equivalence import iverilog, workloads, write_rom
from test_storage import disk
from tools.assemble import assemble
from tools.task import build
CHIP = "rtl/alu.sv rtl/cpu.sv rtl/soc/uart_tx.sv rtl/soc/uart_rx.sv rtl/soc/timer.sv rtl/soc/bus.sv rtl/soc/soc.sv rtl/soc/tb_fram_model.sv rtl/gpu/gpu.sv rtl/chip/memory.sv rtl/chip/tb_blocks.sv hardware/asic/tb_chip.sv"

def core(block, out, flat=True, top="nexo8_cpu"):
    """The netlist with the logic function of each cell, taken from its Liberty file."""
    source = out / "physical.v"  # Fillers, wells and antenna diodes have no logic function.
    netlist = block / "routed.v"
    if not netlist.exists(): netlist = block / "netlist.v"
    text = netlist.read_text()
    source.write_text("".join(s + ";" for s in text.split(";")[:-1] if not any(f"sky130_fd_sc_hd__{c}" in s for c in ("tapv", "decap", "fill", "diode"))) + text.split(";")[-1])
    subprocess.run(["yosys", "-q", "-p", f"read_liberty -ignore_miss_func {block}/cells.lib; read_verilog -overwrite {ROOT}/hardware/asic/clock_gate.v; read_verilog -lib {block}/cells.v; read_verilog {source}; hierarchy -check -top {top}; proc; {"flatten; opt_clean -purge; " if flat else ""}rename {top} nexo8_gates; write_verilog -noattr {out}/core.v"], check=True)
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

def chip(block, rom, what=None, vcd=None):
    """The machine three times, with other contents in its memories and registers at power-up."""
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / "disk.hex").write_text("\n".join(f"{b:02x}" for b in disk({"scene": ("P", build((ROOT / "hardware/asic/scene.asm").read_text()))})))
        gates = core(block, folder, flat=not vcd, top="nexo8_soc")
        subprocess.run(["verilator", "--binary", "--timing", "-j", "0", "-O3", "--x-assign", "unique", "--x-initial", "unique", *["--trace", "--trace-underscore", "--trace-depth", "3"] * bool(vcd),
            "-Wno-fatal", "-Wno-lint", "-Wno-style", "-Wno-MULTIDRIVEN", "--Mdir", str(folder / "sim"), "--top-module", "tb_chip",
            f'-GROM_FILE="{rom.resolve()}"', f'-GDISK_FILE="{folder}/disk.hex"', *CHIP.split(), str(gates)], cwd=ROOT, check=True, capture_output=True)
        options = [f"+VCD={vcd.resolve()}", f"+{what}"] if vcd else []
        jobs = [subprocess.Popen([str(folder / "sim/Vtb_chip"), "+verilator+rand+reset+2", f"+verilator+seed+{seed}", *options], stdout=subprocess.PIPE, text=True) for seed in range(1, 2 if vcd else 4)]
        for job in jobs:
            log = job.communicate()[0]
            if job.returncode or "STEPS" not in log: raise SystemExit(log[-600:])
        if vcd:  # The power tool counts time from zero, not from the first change written down.
            with open(vcd, "rb") as old, open(folder / "vcd", "wb") as new:
                start = None
                for line in old:
                    if line[:1] == b"#":
                        start = int(line[1:]) if start is None else start
                        line = b"#%d\n" % (int(line[1:]) - start)
                    new.write(line)
            shutil.move(folder / "vcd", vcd)
        print(log.split("- hardware")[0] + ("" if vcd else "PASS: three times, the gates equal the RTL in every cycle"))

def main():
    if sys.argv[1] == "--chip": return chip(Path(sys.argv[2]).resolve(), Path(sys.argv[3]), *sys.argv[4:5], *map(Path, sys.argv[5:6]))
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
