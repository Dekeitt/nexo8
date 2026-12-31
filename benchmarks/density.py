"""What ISA v0.2 saves on operating-system code (firmware/atom.asm), and what it
still lacks.

The first table compares the same source for v0.1 and v0.2, both executed. The
second prices encodings that do NOT exist. On the current core one byte fetched
or one access is one cycle, so bytes and accesses saved are cycles saved, before
any memory wait.
"""
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from emulator.nexo8 import Bus, CPU, DECODE
from benchmarks.v01 import lower
from tools.assemble import assemble_with_labels

DATA_PAGE = range(0x2000, 0x2100)
BRANCHES = {"JMP", "JZ", "JNZ", "JC", "JNC"}
MEMORY = {"LDA", "STA", "LDAX", "STAX",
          "ADDM", "SUBM", "ANDM", "ORM", "XORM", "CMPM", "ADCM"}


def decode(memory, pc):
    name, width = DECODE[memory[pc]]
    return name, int.from_bytes(memory[pc + 1:pc + 1 + width], "little"), 1 + width


def profile(source):
    image, labels = assemble_with_labels(source)
    static, pc = {}, 0
    while pc < labels["code_end"]:
        static[pc] = decode(image, pc)
        pc += static[pc][2]
    cpu = CPU(Bus(image))
    executed = Counter()
    while not cpu.halted:
        executed[cpu.pc] += 1
        cpu.step()
    return static, executed, cpu, labels["code_end"]


def main():
    source = (ROOT / "firmware/atom.asm").read_text()
    old_source, routines = lower(source)
    _, _, old, old_size = profile(old_source)
    static, executed, cpu, size = profile(source)
    assert cpu.bus.output == old.bus.output
    old_size += routines  # their initial image is in ROM too
    old_cycles, cycles = (c.bus.reads + c.bus.writes for c in (old, cpu))
    print("Atom, measured (AtomOS H01 on W65C02: 498 B whole)")
    print(f"{'':6} {'bytes':>6} {'instructions':>13} {'bus cycles':>11}")
    print(f"{'v0.1':6} {old_size:6} {old.retired:13} {old_cycles:11}")
    print(f"{'v0.2':6} {size:6} {cpu.retired:13} {cycles:11}")
    print(f"{'':6} {100*size/old_size-100:5.1f}% {100*cpu.retired/old.retired-100:12.1f}% "
          f"{100*cycles/old_cycles-100:10.1f}%\n")

    # One operand byte less in each, over disjoint sets of instructions. Shrinking
    # the code can only bring more branches within reach.
    hypothetical = {
        "short data address": [pc for pc, (op, arg, _) in static.items()
                               if op in MEMORY and arg in DATA_PAGE],
        "relative branch": [pc for pc, (op, arg, length) in static.items()
                            if op in BRANCHES and -128 <= arg - (pc + length) <= 127]}
    hypothetical["both"] = sum(hypothetical.values(), [])
    print(f"{'hypothetical over v0.2':22} {'sites':>5} {'bytes':>6} {'%':>5} {'cycles':>7} {'%':>5}")
    for name, sites in hypothetical.items():
        faster = sum(executed[pc] for pc in sites)
        print(f"{name:22} {len(sites):5} {-len(sites):6} {-100*len(sites)/size:5.1f} "
              f"{-faster:7} {-100*faster/cycles:5.1f}")
    mix = Counter()
    for pc, times in executed.items():
        mix[static[pc][0]] += times
    print("\nexecuted: " + ", ".join(f"{n} {100*k/cpu.retired:.0f}%" for n, k in mix.most_common(8)))


if __name__ == "__main__":
    main()
