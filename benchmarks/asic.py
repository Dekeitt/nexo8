"""How big would Nexo8 be as a chip? Generic gates from Yosys and an inventory of its memories.

No process library is used: transistors are those of plain CMOS gates and flip-flops, before
buffers, clock tree, test logic or wiring. Memories above 512 bits are listed, not built from gates.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, subprocess, tempfile
ROOT = Path(__file__).resolve().parents[1]
RTL = "rtl/alu.sv rtl/cpu.sv rtl/soc/uart_tx.sv rtl/soc/uart_rx.sv rtl/soc/timer.sv rtl/soc/memory.sv rtl/soc/bus.sv rtl/gpu/vram.sv rtl/gpu/gpu.sv rtl/soc/soc.sv"
KEEP = 512
TRANSISTORS = {"$_NOT_": 2, "$_NAND_": 4, "$_NOR_": 4, "$_AOI3_": 6, "$_OAI3_": 6, "$_AOI4_": 8, "$_OAI4_": 8, "$_DFF_P_": 24}

def size(top):
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder)
        def run(script): subprocess.run(["yosys", "-q", "-p", script], cwd=ROOT, check=True, capture_output=True, text=True)
        run(f"read_verilog -sv {RTL}; synth -top {top} -flatten -run begin:fine; opt -full; write_rtlil {out}/a.il; write_json {out}/a.json")
        module = json.loads((out / "a.json").read_text())["modules"][top]
        memories = []
        for name, cell in module["cells"].items():
            if cell["type"] != "$mem_v2": continue
            p = {k: int(v, 2) if set(v) <= {"0", "1"} else 0 for k, v in cell["parameters"].items() if k in ("SIZE", "WIDTH", "RD_PORTS", "WR_PORTS")}
            memories.append((name.lstrip("\\"), p["SIZE"], p["WIDTH"], p["RD_PORTS"], p["WR_PORTS"]))
        big = [m for m in memories if m[1] * m[2] > KEEP]
        # Their cells leave, and their pins stay as pins of the logic.
        cut = f"select -set big {' '.join('c:' + m[0] for m in big)}; expose -evert @big; delete @big; " if big else ""
        run(f"read_rtlil {out}/a.il; {cut}memory_map; opt -full; techmap; opt -fast; dfflegalize -cell $_DFF_P_ x; abc -g cmos4; opt_clean; check; tee -o {out}/s.json stat -json")
        cells = {k: v for k, v in json.loads((out / "s.json").read_text())["modules"][f"\\{top}"]["num_cells_by_type"].items() if k != "$scopeinfo"}  # A note of newer versions, not hardware.
        flops = cells["$_DFF_P_"]
        return {"flops": flops, "gates": sum(cells.values()) - flops, "transistors": sum(n * TRANSISTORS[k] for k, n in cells.items()), "memories": sorted(big, key=lambda m: -m[1] * m[2]), "cells": cells}

if __name__ == "__main__":
    tops = ("nexo8_cpu", "nexo8_gpu", "nexo8_soc")
    (ROOT / "build").mkdir(exist_ok=True)
    if not (ROOT / "build/boot.hex").exists(): subprocess.run(["make", "rom"], cwd=ROOT, check=True)
    with ThreadPoolExecutor(3) as pool: results = dict(zip(tops, pool.map(size, tops)))
    print(f"{'':12}{'flops':>8}{'gates':>8}{'transistors':>13}{'kGE':>7}")
    for top, r in results.items():
        print(f"{top[6:]:12}{r['flops']:8}{r['gates']:8}{r['transistors']:13}{r['transistors'] / 4000:7.1f}")
    for top, r in results.items():
        for name, words, width, reads, writes in r["memories"]: print(f"{top[6:]:12}{name}: {words} x {width}, {reads} read, {writes} write, {words * width / 8192:g} KiB")
