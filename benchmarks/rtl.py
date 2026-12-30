"""Issue #8 experiments: the current core against M1, same programs and oracle.

    python3 benchmarks/rtl.py            cycles and area (Icarus, Yosys)
    python3 benchmarks/rtl.py --timing   adds nextpnr estimates (a few minutes)

M1 is read from Git, so a full clone is needed. Timing figures come from the
place-and-route tool's model, not from a board; no board has been chosen.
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

M1 = "948bbc52ae4a017f08bb3540814ef42762be6ec9"
PROGRAMS = ("boot", "arithmetic256", "copy256", "atom")
DEVICES = {
    "iCE40 HX8K": ("synth_ice40 -flatten -device hx", "nextpnr-ice40",
                   ["--hx8k", "--package", "ct256", "--pcf-allow-unconstrained"], "ICESTORM_LC"),
    "ECP5 25F-6": ("synth_ecp5 -flatten", "nextpnr-ecp5",
                   ["--25k", "--package", "CABGA256", "--speed", "6",
                    "--lpf-allow-unconstrained"], "TRELLIS_COMB|TRELLIS_SLICE"),
}


def run(*command):
    proc = subprocess.run(list(map(str, command)), cwd=ROOT, text=True, capture_output=True)
    if proc.returncode:
        raise SystemExit(f"{command[0]} failed\n{proc.stdout[-2000:]}{proc.stderr[-2000:]}")
    return proc.stdout + proc.stderr


def cycles(tmp, cores, pool):
    programs = {n: rom for n, rom, _ in rtl.workloads() if n in PROGRAMS}
    # Written once: simulations of every core read these files concurrently.
    for name, rom in programs.items():
        rtl.write_rom(tmp / f"{name}.hex", rom)
    jobs = {}
    for core, sources in cores.items():
        (tmp / core).mkdir()
        benches = rtl.build(tmp / core, sources)
        for name, rom in programs.items():
            expected = rtl.reference(rom)[0]
            for bench, executable in benches.items():
                jobs[core, name, bench] = (expected, pool.submit(
                    rtl.simulate, executable, tmp / f"{name}.hex", 0, 1))
    table = {}
    for key, (expected, job) in jobs.items():
        events, stats = job.result()
        rtl.compare("/".join(key), expected, events)
        table[key] = stats[0]
    print("Cycles. bus = ideal, block = plain block RAM, ahead = with read-ahead")
    print(f"{'program':15}" + "".join(f"{c+' '+b:>12}" for c in ("m1", "now")
                                      for b in ("bus", "block", "ahead")))
    for name in PROGRAMS:
        print(f"{name:15}" + "".join(f"{table[c, name, b]:12}" for c in ("m1", "now")
                                     for b in ("bus", "block", "ahead")))
    return table


def area(variants, pool):
    def cells(sources, synth, prefix):
        with tempfile.NamedTemporaryFile("r") as report:
            run("yosys", "-q", "-p", f"read_verilog -sv {' '.join(map(str, sources))}; {synth}; "
                f"tee -q -o {report.name} stat -json")
            kinds = json.load(report)["design"]["num_cells_by_type"]
        return sum(count for kind, count in kinds.items() if kind.startswith(prefix))
    print("\nCore area, all ports observable (Yosys, flattened)")
    print(f"{'core':26} {'generic cells':>13} {'iCE40 LUT4':>11} {'iCE40 FF':>9}")
    jobs = []
    for name, sources in variants.items():
        ice = "synth_ice40 -flatten -device hx -top nexo8_cpu"
        jobs.append((name, [pool.submit(cells, sources, "synth -flatten -top nexo8_cpu", ""),
                            pool.submit(cells, sources, ice, "SB_LUT4"),
                            pool.submit(cells, sources, ice, "SB_DFF")]))
    for name, row in jobs:
        print(f"{name:26} {row[0].result():13} {row[1].result():11} {row[2].result():9}")


def timing(tmp, cores, table, pool, seeds):
    noise = random.Random(8)  # a full ROM, so that synthesis cannot shrink it
    (tmp / "noise.hex").write_text("\n".join(f"{noise.randrange(256):02x}" for _ in range(8192)))
    machines = {"m1 block": ("m1", 0, 0), "adder block": ("adder", 0, 0), "m1 ahead": ("m1", 1, 0),
                "now block": ("now", 0, 0), "now ahead": ("now", 1, 0),
                "now ahead + trace": ("now", 1, 1)}

    def synthesise(device, name):
        core, ahead, trace = machines[name]
        out = tmp / f"{device}-{name}.json".replace(" ", "_")
        run("yosys", "-q", "-p", f"read_verilog -sv {' '.join(map(str, cores[core]))} rtl/memory.sv "
            f"rtl/timing_top.sv; chparam -set ROM_FILE \"{tmp / 'noise.hex'}\" -set READ_AHEAD {ahead} "
            f"-set TRACE {trace} nexo8_timing_top; {DEVICES[device][0]} -top nexo8_timing_top -json {out}")
        return out

    def place(device, netlist, seed):
        _, tool, options, cell = DEVICES[device]
        log = run(tool, *options, "--json", netlist, "--freq", 100, "--seed", seed,
                  "--timing-allow-fail", "--threads", 1) if tool.endswith("ecp5") else run(
                  tool, *options, "--json", netlist, "--freq", 100, "--seed", seed, "--timing-allow-fail")
        clock = float(re.findall(r"Max frequency for clock .*?: ([\d.]+) MHz", log)[-1])
        return clock, int(re.search(rf"(?:{cell}):\s+(\d+)/", log).group(1))

    for device in DEVICES:
        netlists = {n: pool.submit(synthesise, device, n) for n in machines}
        jobs = {n: [pool.submit(place, device, netlists[n].result(), s)
                    for s in range(1, seeds + 1)] for n in machines}
        print(f"\n{device}: CPU + memory, {seeds} placement seeds (tool estimate)")
        print(f"{'machine':20} {'cells':>6} {'MHz median (range)':>22} "
              + "".join(f"{p + ' us':>17}" for p in PROGRAMS))
        for name, runs in jobs.items():
            results = [j.result() for j in runs]
            clocks = sorted(r[0] for r in results)
            clock = statistics.median(clocks)
            core, bench = name.split()[:2]
            print(f"{name:20} {results[0][1]:6} {clock:8.1f} ({clocks[0]:.1f}-{clocks[-1]:.1f})"
                  .ljust(51) + "".join(f"{table[core, p, bench] / clock:17.2f}" for p in PROGRAMS), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--timing", action="store_true")
    parser.add_argument("--seeds", type=int, default=9)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor(os.cpu_count()) as pool:
        tmp = Path(directory)
        old = []
        for name in ("alu.sv", "cpu.sv"):
            old.append(tmp / f"m1_{name}")
            old[-1].write_text(run("git", "show", f"{M1}:rtl/{name}"))
        new = [ROOT / "rtl/alu.sv", ROOT / "rtl/cpu.sv"]
        cores = {"m1": old, "adder": [new[0], old[1]], "now": new}
        table = cycles(tmp, cores, pool)
        area({"M1": old, "M1 + shared adder": cores["adder"], "now": new}, pool)
        if args.timing:
            timing(tmp, cores, table, pool, args.seeds)


if __name__ == "__main__":
    main()
