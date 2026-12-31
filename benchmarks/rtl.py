"""The current machine against the published M3.2 baseline: same programs, same oracle.

    python3 benchmarks/rtl.py            cycles and area (Icarus, Yosys)
    python3 benchmarks/rtl.py --timing   adds nextpnr estimates (about a minute)
    python3 benchmarks/rtl.py --baseline b520125 --timing   only ISA v0.3 (several minutes)

The baseline is read from Git, so a full clone is needed. It lacks the
instructions of ISA v0.2 and v0.3: it runs the v0.1 translation of Atom, and the current
machine runs the three versions. Timing figures come
from the place-and-route tool's model; nothing has been measured on a board.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import rtl_equivalence as rtl
from benchmarks.v01 import lower, v02
from tools.assemble import assemble

BASELINE = "9367631"  # M3.2: the M1 core with events on its SoC, last version before this one
CORE = ("rtl/alu.sv", "rtl/cpu.sv")
PROGRAMS = ("boot", "arithmetic256", "copy256", "atom-v01", "atom-v02", "atom")
SEEDS = 9
# device: synthesis, place and route, cell counter, SPRAM, top, extra sources
DEVICES = {
    "iCEBreaker (iCE40 UP5K, SPRAM)": (
        "synth_ice40", ["nextpnr-ice40", "--up5k", "--package", "sg48", "--freq", "12",
                        "--pcf", "hardware/icebreaker/pins.pcf", "--no-promote-globals"],
        "ICESTORM_LC", "nexo8_icebreaker", ["hardware/icebreaker/top.sv"]),
    "ECP5 25F-6 (block RAM)": (
        "synth_ecp5", ["nextpnr-ecp5", "--25k", "--package", "CABGA256", "--speed", "6",
                       "--freq", "100", "--threads", "1", "--lpf-allow-unconstrained"],
        "TRELLIS_COMB|TRELLIS_SLICE", "nexo8_soc", []),
}


def run(*command):
    proc = subprocess.run(list(map(str, command)), cwd=ROOT, text=True, capture_output=True)
    if proc.returncode:
        raise SystemExit(f"{command[0]} failed\n{proc.stdout[-2000:]}{proc.stderr[-2000:]}")
    return proc.stdout + proc.stderr


def cycles(tmp, machines, pool):
    programs = {n: rom for n, rom, _ in rtl.workloads() if n in PROGRAMS}
    programs["atom-v01"] = assemble(lower((ROOT / "firmware/atom.asm").read_text())[0])
    programs["atom-v02"] = assemble(v02((ROOT / "firmware/atom.asm").read_text()))
    # Written once: simulations of every machine read these files concurrently.
    for name, rom in programs.items():
        rtl.write_rom(tmp / f"{name}.hex", rom)

    def simulate(bench, machine, name):
        core, soc = machines[machine]
        rom_file, executable = tmp / f"{name}.hex", tmp / f"{bench}-{machine}-{name}.vvp"
        if bench == "soc":
            rtl.build_soc(executable, rom_file, 1, core, soc)
        else:
            rtl.iverilog("tb_cpu", executable, *core, "rtl/tb_cpu.sv")
        events, stats = rtl.simulate(executable, rom_file, 0, 1)
        rtl.compare(f"{bench}/{machine}/{name}", rtl.reference(programs[name])[0], events)
        return stats[0]

    def runs(core, name):
        """Whether the core has the instructions of the program."""
        needed = {"atom-v02": "8'h28", "atom": "8'h70"}.get(name, "")
        return needed in (ROOT / core[1]).read_text()

    columns = [("ideal", "baseline"), ("ideal", "now")] + [("soc", m) for m in machines]
    jobs = {(b, m, p): pool.submit(simulate, b, m, p) for b, m in columns for p in PROGRAMS
            if runs(machines[m][0], p)}
    table = {key: job.result() for key, job in jobs.items()}
    print("Cycles. ideal = memory without latency, soc = real memories, UART waits excluded")
    print(f"{'program':15}" + "".join(f"{b + ' ' + m:>15}" for b, m in columns))
    for name in PROGRAMS:
        print(f"{name:15}" + "".join(
            f"{table.get((b, m, name), 'newer ISA'):>15}" for b, m in columns))
    return table


def area(machines, pool):
    def cells(core, synth, prefix, trace):
        # Without trace: the ports a real system leaves unconnected are removed.
        ports = "" if trace else ("delete -output " + " ".join(
            f"nexo8_cpu/w:{p}" for p in "retire_valid retire_pc retire_opcode pc sp a x z c "
            "sleeping irq_enabled irq_active".split()) + ";")
        with tempfile.NamedTemporaryFile("r") as report:
            run("yosys", "-q", "-p", f"read_verilog -sv {' '.join(map(str, core))}; "
                f"hierarchy -top nexo8_cpu; proc; {ports} {synth}; "
                f"tee -q -o {report.name} stat -json")
            kinds = json.load(report)["design"]["num_cells_by_type"]
        return sum(count for kind, count in kinds.items() if kind.startswith(prefix))

    print("\nCore area (Yosys)")
    print(f"{'core':22} {'generic cells':>13} {'iCE40 LUT4':>11} {'iCE40 FF':>9}")
    ice = "synth_ice40 -device u -top nexo8_cpu"
    rows = [(f"{m}{', trace ports' if trace else ''}", machines[m][0], trace)
            for m in ("baseline", "now") for trace in (False, True)]
    jobs = [(name, [pool.submit(cells, core, synth, prefix, trace) for synth, prefix in
                    (("synth -flatten -top nexo8_cpu", ""), (ice, "SB_LUT4"), (ice, "SB_DFF"))])
            for name, core, trace in rows]
    for name, row in jobs:
        print(f"{name:22} {row[0].result():13} {row[1].result():11} {row[2].result():9}")


def timing(tmp, machines, table, pool, old):
    noise = random.Random(8)  # a full ROM, so that synthesis cannot shrink it
    (tmp / "noise.hex").write_text("\n".join(f"{noise.randrange(256):02x}" for _ in range(8192)))

    old_wrappers = {f: old(f) for f in ("rtl/soc/soc.sv", "hardware/icebreaker/top.sv", "hardware/icebreaker/pins.pcf")}

    def synthesise(device, machine):
        synth, _, _, top, extra = DEVICES[device]
        out, source = tmp / f"{top}-{machine}.json", tmp / f"{top}-{machine}.sv"
        # The default ROM path is replaced in a copy: Yosys 0.33 has no string -chparam.
        soc = machines[machine][1]
        gpu = "gpu_valid" in (ROOT / soc[-1]).read_text()  # its files are always the current ones
        wrappers = ["rtl/soc/soc.sv", *extra]
        files = [*machines[machine][0], *soc, *["rtl/gpu/vram.sv", "rtl/gpu/gpu.sv"] * gpu,
                 *(wrappers if machine == "now" else [old_wrappers[f] for f in wrappers])]
        source.write_text("\n".join((ROOT / f).read_text() for f in files)
                          .replace("build/boot.hex", str(tmp / "noise.hex")))
        run("yosys", "-q", "-p", f"read_verilog -sv {source}; {synth} -top {top} -json {out}")
        return out

    def place(device, netlist, seed, machine):
        _, command, cell, _, _ = DEVICES[device]
        if machine != "now" and "--pcf" in command:
            command = [str(old_wrappers[f]) if f == "hardware/icebreaker/pins.pcf" else f for f in command]
        log = run(*command, "--json", netlist, "--seed", seed, "--timing-allow-fail")
        return (float(re.findall(r"Max frequency for clock .*?: ([\d.]+) MHz", log)[-1]),
                int(re.search(rf"(?:{cell}):\s+(\d+)/", log).group(1)))

    for device in DEVICES:
        netlists = {m: pool.submit(synthesise, device, m) for m in machines}
        jobs = {m: [pool.submit(place, device, netlists[m].result(), s, m)
                    for s in range(1, SEEDS + 1)] for m in machines}
        print(f"\n{device}: whole SoC, {SEEDS} placement seeds (tool estimate)")
        print(f"{'machine':10} {'cells':>6} {'MHz median (range)':>22} "
              + "".join(f"{p + ' us':>17}" for p in PROGRAMS))
        for machine, runs in jobs.items():
            results = [j.result() for j in runs]
            clocks = sorted(r[0] for r in results)
            clock = statistics.median(clocks)
            print(f"{machine:10} {results[0][1]:6} {clock:8.1f} ({clocks[0]:.1f}-{clocks[-1]:.1f})"
                  .ljust(41) + "".join(f"{table['soc', machine, p] / clock:17.2f}"
                                       if ('soc', machine, p) in table else f"{'-':>17}"
                                       for p in PROGRAMS), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--timing", action="store_true")
    parser.add_argument("--baseline", default=BASELINE, metavar="REF")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor(os.cpu_count()) as pool:
        tmp = Path(directory)

        def old(name):
            path = tmp / name.replace("/", "_")
            path.write_text(run("git", "show", f"{args.baseline}:{name}"))
            return path

        core, soc = [old(n) for n in CORE], [old(n) for n in rtl.SOC]
        machines = {"baseline": (core, soc), "adder": ([CORE[0], core[1]], soc),
                    "core": (CORE, soc), "now": (CORE, rtl.SOC)}
        if args.baseline != BASELINE:  # the steps in between belong to that baseline
            del machines["adder"], machines["core"]
        table = cycles(tmp, machines, pool)
        area(machines, pool)
        if args.timing:
            timing(tmp, machines, table, pool, old)


if __name__ == "__main__":
    main()
