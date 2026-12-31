#!/usr/bin/env python3
"""Place and route Nexo8 blocks in SKY130, as a study. See ../../docs/m6-asic.md.

Needs Yosys, the `openroad` Python package and the sky130A files of open_pdks:
    python run.py --pdk .../sky130A --top nexo8_cpu --period 10 -o build/asic-cpu
"""
import argparse, json, os, re, subprocess, sys
from collections import defaultdict
from pathlib import Path
import sram
ROOT = Path(__file__).resolve().parents[2]
RTL = "rtl/alu.sv rtl/cpu.sv rtl/soc/uart_tx.sv rtl/soc/uart_rx.sv rtl/soc/timer.sv rtl/soc/memory.sv rtl/soc/bus.sv rtl/gpu/vram.sv rtl/gpu/gpu.sv rtl/soc/soc.sv"
CHIP = RTL.replace("rtl/gpu/vram.sv", "").replace("rtl/soc/memory.sv", "rtl/chip/memory.sv")

# What rtl/chip/memory.sv takes from the process: a clock gate and an SRAM that only has pins.
CELLS = """module nexo8_clock_gate(input clk, en, output gated);
    (* keep *) sky130_fd_sc_hd__dlclkp_4 gate(.CLK(clk), .GATE(en), .GCLK(gated));
endmodule
(* blackbox *) module nexo8_sram(input clk0, csb0, web0, input [7:0] wmask0, input [9:0] addr0, input [63:0] din0, output [63:0] dout0);
endmodule
"""

def without(liberty, cells, out):
    """Copy a Liberty file without the cells that synthesis must not use."""
    keep, skip = [], False
    for line in liberty.read_text().splitlines(True):
        if m := re.match(r'    cell \("?([^")]+)"?\)', line): skip = m[1] in cells
        elif line.startswith("}"): skip = False
        if not skip: keep.append(line)
    out.write_text("".join(keep))

def gate_clocks(path, smallest=4):
    """Registers that share a write enable get a clock that stops when it is off, instead of a multiplexer per bit.
    The port `quiet` of the CPU, if there is one, stops all of them at once."""
    design, total = json.loads(path.read_text()), []
    for module in design["modules"].values():
        cells, groups = module["cells"], defaultdict(list)
        for name, cell in cells.items():
            if cell["type"] == "$dffe":
                polarity = tuple(int(cell["parameters"][p], 2) for p in ("CLK_POLARITY", "EN_POLARITY"))
                groups[cell["connections"]["CLK"][0], cell["connections"]["EN"][0], polarity].append(name)
        free = 1 + max((b for c in cells.values() for bits in c["connections"].values() for b in bits if isinstance(b, int)), default=1)
        free = max(free, 1 + max((b for n in module["netnames"].values() for b in n["bits"] if isinstance(b, int)), default=1))
        def gate(name, bits, clock, enable):
            nonlocal free
            total.append(bits); free += 1
            cells[f"clock_gate_{name}"] = dict(hide_name=0, type=f"sky130_fd_sc_hd__dlclkp_{1 if bits < 8 else 2 if bits < 20 else 4}", parameters={}, attributes={"keep": "1"},
                port_directions=dict(CLK="input", GATE="input", GCLK="output"), connections=dict(CLK=[clock], GATE=[enable], GCLK=[free - 1]))
            return free - 1
        ands = {c["connections"]["Y"][0]: [c["connections"][p][0] for p in "AB" if len(c["connections"][p]) == 1]
                for c in cells.values() if c["type"] == "$and" and len(c["connections"]["Y"]) == 1}
        leaves, shared = defaultdict(list), defaultdict(list)
        for n, ((clock, enable, polarity), members) in enumerate(groups.items()):
            bits = sum(len(cells[m]["connections"]["Q"]) for m in members)
            if bits < smallest: continue
            assert polarity == (1, 1), "only rising edges and enables that are 1"
            gated = gate(n, bits, clock, enable)
            leaves[enable].append(f"clock_gate_{n}")
            for m in members:
                cell = cells[m]; cell["type"] = "$dff"; cell["connections"]["CLK"] = [gated]
                del cell["parameters"]["EN_POLARITY"], cell["connections"]["EN"], cell["port_directions"]["EN"]
        # The words of a memory: each has its gate, and one more stops the clock of all those gates between writes.
        for enable, names in leaves.items():
            for common in ands.get(enable, ()): shared[common] += names
        for n, (common, names) in enumerate(sorted(shared.items(), key=lambda x: -len(x[1]))):
            names = [g for g in names if cells[g]["connections"]["CLK"] == module["ports"]["clk"]["bits"]]
            if len(names) < 32: continue
            bank = gate(f"all_{n}", 32, *module["ports"]["clk"]["bits"], common)
            for g in names: cells[g]["connections"]["CLK"] = [bank]
            total.pop(); print(f"One clock gate before the {len(names)} of a memory")
        if quiet := module["ports"].pop("quiet", None):
            clock, = module["ports"]["clk"]["bits"]
            sinks = [c for c in cells.values() if c["connections"].get("CLK") == [clock]]
            cells["awake"] = dict(hide_name=0, type="$_NOT_", parameters={}, attributes={}, port_directions=dict(A="input", Y="output"), connections=dict(A=quiet["bits"], Y=[free]))
            free += 1
            core = gate("all", len(sinks), clock, free - 1)
            for cell in sinks: cell["connections"]["CLK"] = [core]
    path.write_text(json.dumps(design)); print("Gated clocks:", len(total), "for", sum(total), "registers", flush=True)

def main():
    p = argparse.ArgumentParser(); p.add_argument("--pdk", type=Path, required=True); p.add_argument("--top", default="nexo8_cpu")
    p.add_argument("--rom", type=Path, default=ROOT / "build/boot.hex", help="contents of the ROM, for nexo8_soc"); p.add_argument("--period", type=float, default=10); p.add_argument("--density", type=float, default=55); p.add_argument("-o", "--out", type=Path, required=True)
    p.add_argument("--start", choices=("netlist", "placed"), help="continue a run from its netlist or its placement"); p.add_argument("--synthesis-only", action="store_true"); p.add_argument("--report", action="store_true", help="only report on a block already routed")
    p.add_argument("--no-gating", action="store_true", help="a clock that never stops, to compare"); p.add_argument("--activity", type=Path, help="VCD of the routed netlist, for power"); p.add_argument("--scope", default="tb_gates/gates"); a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True); out, pdk = a.out.resolve(), a.pdk.resolve()
    lib = pdk / "libs.ref/sky130_fd_sc_hd"
    unused = {w for f in ("drc_exclude", "no_synth") for w in (pdk / f"libs.tech/openlane/sky130_fd_sc_hd/{f}.cells").read_text().split() if w.startswith("sky130")}
    if a.start: return finish(a, out, pdk, unused)
    if a.report: return openroad(a, out, pdk, unused)
    gates = {c for c in unused if "__dlclkp_" in c}  # Excluded from automatic use, but gate_clocks places them.
    without(lib / "lib/sky130_fd_sc_hd__ss_100C_1v60.lib", unused - gates, out / "synth.lib")
    # Memories are macros: they leave, and their pins stay as pins of the block. Read-only
    # ones under 1,024 words are not memories but the decoding tables of the CPU.
    # The CPU leaves without the ports that only show its state to the tests.
    hide = f"delete -output o:retire_* o:pc o:sp o:a o:x o:z o:c {'o:quiet' * a.no_gating}; "
    # The whole machine is a chip: its RAM is made of SRAM blocks, and all the rest, of cells.
    chip = a.top == "nexo8_soc"
    (out / "cells.v").write_text(CELLS)
    read = f"""read_liberty -lib {out}/synth.lib; read_verilog -sv -DCHIP_BLOCKS {CHIP} {out}/cells.v
        chparam -set ROM_FILE "{a.rom.resolve()}" -set CLK_HZ 12562500 {a.top}""" if chip else f"read_verilog -sv {RTL}"
    first = f"""{read}; synth -top {a.top} -flatten -run begin:fine
        {hide if a.top == "nexo8_cpu" else ""}opt -full
        select -set big t:$mem_v2 r:SIZE>64 %i r:WR_PORTS>0 r:SIZE>1023 %u %i; {"expose -evert @big; delete @big; " if a.top == "nexo8_gpu" else ""}memory_map; opt -full
        dffunmap -srst-only; opt -full -nosdff; rename -enumerate; write_json {out}/registers.json"""
    script = f"""read_liberty -lib {out}/synth.lib; {f"read_verilog {out}/cells.v;" if chip else ""} read_json {out}/registers.json
        hierarchy -top {a.top}; synth -top {a.top} -run fine:check; dfflibmap -liberty {out}/synth.lib; opt
        abc -liberty {out}/synth.lib -D {int(a.period * 600)} -constr {out}/abc.constr; setattr -mod -unset keep_hierarchy *; flatten; opt_clean -purge
        setundef -zero; splitnets; hilomap -hicell sky130_fd_sc_hd__conb_1 HI -locell sky130_fd_sc_hd__conb_1 LO; opt_clean -purge
        check -assert; stat -liberty {out}/synth.lib; write_verilog -noattr -noexpr -nohex -nodec {out}/netlist.v"""
    (out / "cells.lib").write_bytes((lib / "lib/sky130_fd_sc_hd__tt_025C_1v80.lib").read_bytes())  # For gate_check.py.
    (out / "abc.constr").write_text("set_driving_cell sky130_fd_sc_hd__buf_4\nset_load 33.4\n")
    with open(out / "synth.log", "w") as log:
        for step in (first, script):
            (out / "synth.ys").write_text(step)
            subprocess.run(["yosys", str(out / "synth.ys")], cwd=ROOT, stdout=log, stderr=log, check=True)
            if step is first:
                design = json.loads((out / "registers.json").read_text())
                design["modules"] = {name: m for name, m in design["modules"].items() if name == a.top or "nexo8_rom_bit" in name}  # The cells are read again.
                (out / "registers.json").write_text(json.dumps(design))
                if not a.no_gating: gate_clocks(out / "registers.json")
    print(re.findall(r"Chip area.*|Number of cells:.*", (out / "synth.log").read_text())[-2:], flush=True)
    if a.synthesis_only: return
    finish(a, out, pdk, unused)

def finish(a, out, pdk, unused):
    if a.report: return openroad(a, out, pdk, unused)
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
        unused=" ".join(sorted(unused)), chip=int(a.top == "nexo8_soc"), activity=a.activity.resolve() if a.activity else "", scope=a.scope)
    sram.write(out)
    tcl("\n".join(f"set {k} {{{v}}}" for k, v in values.items()) + f"\nset_thread_count {os.cpu_count()}\nsource {here}/setup.tcl")
    if a.report: return tcl(f"source {here}/report.tcl")
    flow, routing = (here / "flow.tcl").read_text().split("### ROUTING", 1)
    before, after = flow.split("### FLOORPLAN", 1)
    layers = after[after.index("if {$chip} {\n    # Long wires"):after.index("# The logic of the whole chip")]
    if a.start == "placed": return tcl(f"read_db {out}/placed.odb\nforeach cell $unused {{ catch {{set_dont_use $cell}} }}\nsource {here}/constraints.tcl\nset_propagated_clock [all_clocks]\n{layers}#{routing}")
    tcl(before)
    floorplan, margin = design.getFloorplan(), design.micronToDBU(6)
    if a.top == "nexo8_soc":  # The size is given, and here it can only be asked for as a utilisation.
        width, height = (side - 12 for side in sram.DIE)
        cells = float(design.evalTclString("set total 0; foreach i [[ord::get_db_block] getInsts] { set m [$i getMaster]; set total [expr {$total + 1e-6 * [$m getWidth] * [$m getHeight]}] }; set total"))
        floorplan.initFloorplan(100 * cells / (width * height), height / width, margin, margin, margin, margin, floorplan.findSite("unithd"))
        for name, (x, y, turn) in sram.places().items(): tcl(f"""foreach i [[ord::get_db_block] getInsts] {{
            if {{[string map {{\\\\ {{}}}} [$i getName]] == {{{name}}}}} {{ $i setOrient {turn}; $i setLocation {design.micronToDBU(x)} {design.micronToDBU(y)}; $i setPlacementStatus FIRM; puts "Placed {name.split(chr(91))[0]}" }}
        }}""")
        for box in sram.gaps(): tcl(f"[odb::dbBlockage_create [ord::get_db_block] {' '.join(str(design.micronToDBU(v)) for v in box)}] setSoft")
    else: floorplan.initFloorplan(a.density, 1.0, margin, margin, margin, margin, floorplan.findSite("unithd"))
    for layer, x, y in (("li1", 0.46, 0.34), ("met1", 0.34, 0.34), ("met2", 0.46, 0.46), ("met3", 0.68, 0.68), ("met4", 0.92, 0.92), ("met5", 3.4, 3.4)):
        floorplan.makeTracks(design.getTech().getDB().getTech().findLayer(layer), *map(design.micronToDBU, (x / 2, x, y / 2, y)))
    tcl("#" + after)
    tcl("#" + routing)

if __name__ == "__main__": main()
