#!/usr/bin/env python3
"""Place and route Nexo8 blocks in SKY130, as a study. See ../../docs/m6-asic.md.

Needs Yosys, the `openroad` Python package and the sky130A files of open_pdks:
    python run.py --pdk .../sky130A --top nexo8_cpu --period 10 -o build/asic-cpu
"""
import argparse, os, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
RTL = "rtl/alu.sv rtl/cpu.sv rtl/soc/uart_tx.sv rtl/soc/uart_rx.sv rtl/soc/timer.sv rtl/soc/memory.sv rtl/soc/bus.sv rtl/gpu/vram.sv rtl/gpu/gpu.sv rtl/soc/soc.sv"

def without(liberty, cells, out):
    """Copy a Liberty file without the cells that synthesis must not use."""
    keep, skip = [], False
    for line in liberty.read_text().splitlines(True):
        if m := re.match(r'    cell \("?([^")]+)"?\)', line): skip = m[1] in cells
        elif line.startswith("}"): skip = False
        if not skip: keep.append(line)
    out.write_text("".join(keep))

def main():
    p = argparse.ArgumentParser(); p.add_argument("--pdk", type=Path, required=True); p.add_argument("--top", default="nexo8_cpu")
    p.add_argument("--period", type=float, default=10); p.add_argument("--density", type=float, default=55); p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--synthesis-only", action="store_true"); p.add_argument("--report", action="store_true", help="only report on a block already routed")
    p.add_argument("--activity", type=Path, help="VCD of the routed netlist, for power"); p.add_argument("--scope", default="tb_cpu/dut"); a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True); out, pdk = a.out.resolve(), a.pdk.resolve()
    lib = pdk / "libs.ref/sky130_fd_sc_hd"
    unused = {w for f in ("drc_exclude", "no_synth") for w in (pdk / f"libs.tech/openlane/sky130_fd_sc_hd/{f}.cells").read_text().split() if w.startswith("sky130")}
    if a.report: return openroad(a, out, pdk, unused)
    without(lib / "lib/sky130_fd_sc_hd__ss_100C_1v60.lib", unused, out / "synth.lib")
    # Memories are macros: they leave, and their pins stay as pins of the block. Read-only
    # ones under 1,024 words are not memories but the decoding tables of the CPU.
    script = f"""read_liberty -lib {out}/synth.lib; read_verilog -sv {RTL}; synth -top {a.top} -flatten -run begin:fine; opt -full
        select -set big t:$mem_v2 r:SIZE>64 %i r:WR_PORTS>0 r:SIZE>1023 %u %i; {"expose -evert @big; delete @big; " if a.top != "nexo8_cpu" else ""}memory_map; opt -full
        synth -top {a.top} -run fine:check; dfflibmap -liberty {out}/synth.lib; opt
        abc -liberty {out}/synth.lib -D {int(a.period * 600)} -constr {out}/abc.constr; opt_clean -purge
        setundef -zero; splitnets; hilomap -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO; opt_clean -purge
        check -assert; stat -liberty {out}/synth.lib; write_verilog -noattr -noexpr -nohex -nodec {out}/netlist.v"""
    (out / "cells.lib").write_bytes((lib / "lib/sky130_fd_sc_hd__tt_025C_1v80.lib").read_bytes())  # For gate_check.py.
    (out / "abc.constr").write_text("set_driving_cell sky130_fd_sc_hd__buf_4\nset_load 33.4\n")
    (out / "synth.ys").write_text(script)
    with open(out / "synth.log", "w") as log: subprocess.run(["yosys", str(out / "synth.ys")], cwd=ROOT, stdout=log, stderr=log, check=True)
    print(re.findall(r"Chip area.*|Number of cells:.*", (out / "synth.log").read_text())[-2:], flush=True)
    if a.synthesis_only: return
    openroad(a, out, pdk, unused)
    subprocess.run([sys.executable, __file__, *sys.argv[1:], "--report"], check=True)  # A database per process.

def openroad(a, out, pdk, unused):
    import openroadpy
    here = Path(__file__).resolve().parent
    tech = openroadpy.Tech()  # Must outlive the design.
    design = openroadpy.Design(tech)
    def tcl(text):
        if error := design.evalTclString("if {[catch {" + text + "\n} message]} {set message $::errorInfo} else {set message {}}"): raise SystemExit(error)
    values = dict(top=a.top, period=a.period, density=a.density, spread=min(0.9, a.density / 100 + 0.12), lib=pdk / "libs.ref/sky130_fd_sc_hd", pdk=pdk, out=out, here=here,
        unused=" ".join(sorted(unused)), activity=a.activity.resolve() if a.activity else "", scope=a.scope)
    tcl("\n".join(f"set {k} {{{v}}}" for k, v in values.items()) + f"\nset_thread_count {os.cpu_count()}\nsource {here}/setup.tcl")
    if a.report: return tcl(f"source {here}/report.tcl")
    before, after = (here / "flow.tcl").read_text().split("### FLOORPLAN", 1)
    tcl(before)
    floorplan, margin = design.getFloorplan(), design.micronToDBU(6)
    floorplan.initFloorplan(a.density, 1.0, margin, margin, margin, margin, floorplan.findSite("unithd"))
    for layer, x, y in (("li1", 0.46, 0.34), ("met1", 0.34, 0.34), ("met2", 0.46, 0.46), ("met3", 0.68, 0.68), ("met4", 0.92, 0.92), ("met5", 3.4, 3.4)):
        floorplan.makeTracks(design.getTech().getDB().getTech().findLayer(layer), *map(design.micronToDBU, (x / 2, x, y / 2, y)))
    tcl("#" + after)

if __name__ == "__main__": main()
