"""What each version of the ISA saves on real code, and what others would save.

Two programs: Atom (firmware/atom.asm), and NexoOS (os/nexoos.asm) in the session of
tests/os_integration.py. The first table is measured: the same source, executed. The
second prices encodings on ISA v0.2 without executing them. On this core one byte
fetched or one access is one cycle, so cycles exclude memory waits and the UART.
"""
from collections import Counter
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from emulator.nexo8 import DATA_PAGE, DECODE, JUMPS, Bus, CPU
from emulator.nexo8_os import MonitorBus
from benchmarks.v01 import lower, v02
from os_integration import session
from tools.assemble import assemble, assemble_with_labels

DATA = {"LDA", "STA", "ADDM", "SUBM", "ANDM", "ORM", "XORM", "CMPM", "ADCM"}


def profile(source, monitor=False):
    """Instructions [(address, name, operand, length)], times executed, and the CPU."""
    lines, count = [], 0
    for line in source.splitlines():
        code = re.sub(r"^\s*\w+:", "", line.split(";")[0]).strip()
        if code and code[0] != "." and "=" not in code:
            if ":" in line.split(";")[0]:
                raise ValueError(f"label and instruction in one line: {line}")
            lines.append(f"site_{count}:")
            count += 1
        lines.append(line)
    image, labels = assemble_with_labels("\n".join(lines))
    code = []
    for n in range(count):
        pc = labels[f"site_{n}"]
        name, width = DECODE[image[pc]]
        code.append((pc, name, int.from_bytes(image[pc + 1:pc + 1 + width], "little"), 1 + width))
    app = assemble((ROOT / "os/apps/hello.asm").read_text(), origin=0x2100, max_size=255)
    cpu, times = CPU(MonitorBus(image, session(app)) if monitor else Bus(image)), Counter()
    while not cpu.halted:
        if not cpu.sleeping:
            times[cpu.pc] += 1
        cpu.step()
        if monitor:
            cpu.bus.update_ticks(cpu.retired // 100)
    return code, times, cpu


def candidates(code):
    """name -> (saved bytes, saved cycles, address) of each place where it applies."""
    def data(page, names):
        return [(1, 1, pc) for pc, op, arg, _ in code if op in names and arg >> 8 == page]

    def sequence(saved, *names):
        return [(*saved, code[n][0]) for n in range(len(code) - len(names) + 1)
                if all(code[n + i][1] in names[i] for i in range(len(names)))]

    def branch(names, reach):
        return [(1, 1, pc) for pc, op, arg, _ in code if op in names and reach(pc, arg)]

    near = lambda pc, arg: -128 <= arg - pc - 2 <= 127
    counters = [(5, 5, a[0]) for a, b, c in zip(code, code[1:], code[2:])
                if (a[1], c[1]) == ("LDA", "STA") and b[1] in ("ADD", "SUB")
                and a[2] == c[2] and b[2] == 1]
    return {
        "* short data address": data(DATA_PAGE, DATA),
        "* same-page jump": branch(JUMPS, lambda pc, arg: pc + 1 >> 8 == arg >> 8),
        "relative jump": branch(JUMPS, near),
        "relative CALL": branch(("CALL",), near),
        "short indexed address": data(DATA_PAGE, ("LDAX", "STAX")),
        "short address, FE page": data(0xFE, DATA),
        "short address, FF page": data(0xFF, DATA),
        "INC/DEC memory": counters,
        "store immediate": sequence((1, 1), ("LDI",), ("STA",)),
        "LDX from memory": sequence((1, 1), ("LDA",), ("TAX",)),
        "compare X": sequence((1, 1), ("TXA",), ("CMP", "CMPM")),
    }


def main():
    atom, nexoos = (ROOT / "firmware/atom.asm").read_text(), (ROOT / "os/nexoos.asm").read_text()
    old, routines = lower(atom)
    versions = [("Atom", "v0.1", old, False), ("Atom", "v0.2", v02(atom), False),
                ("Atom", "v0.3", atom, False), ("NexoOS", "v0.2", v02(nexoos), True),
                ("NexoOS", "v0.3", nexoos, True)]
    results, outputs = {}, {}
    print("Measured (Atom on the W65C02: 498 B with its data)")
    print(f"{'program':8}{'ISA':6}{'code B':>7}{'instructions':>14}{'cycles':>9}{'code':>8}{'cycles':>8}")
    for program, isa, source, monitor in versions:
        code, times, cpu = results[program, isa] = profile(source, monitor)
        size = sum(site[3] for site in code) + (routines if isa == "v0.1" else 0)
        cycles = cpu.bus.reads + cpu.bus.writes
        # The clock of NexoOS advances with instructions, which do not change with v0.3.
        assert cpu.bus.output == outputs.setdefault(program, cpu.bus.output)
        change = "" if isa == versions[0][1] or (program, isa) == ("NexoOS", "v0.2") else (
            f"{100 * size / before[0] - 100:7.1f}%{100 * cycles / before[1] - 100:7.1f}%")
        print(f"{program:8}{isa:6}{size:7}{cpu.retired:14}{cycles:9} {change}")
        before = size, cycles

    print(f"\n{'Priced on v0.2 (* now in v0.3)':32}" + "".join(
        f"{p + ' sites':>13}{'bytes':>8}{'cycles':>8}" for p in ("Atom", "NexoOS")))
    columns = {p: (candidates(results[p, "v0.2"][0]), *results[p, "v0.2"]) for p in ("Atom", "NexoOS")}
    for name in columns["Atom"][0]:
        text = f"{name:32}"
        for sites, code, times, cpu in columns.values():
            saved = sites[name]
            size, cycles = sum(site[3] for site in code), cpu.bus.reads + cpu.bus.writes
            text += (f"{len(saved):13}{-100 * sum(s[0] for s in saved) / size:7.1f}%"
                     f"{-100 * sum(s[1] * times[s[2]] for s in saved) / cycles:7.1f}%")
        print(text)


if __name__ == "__main__":
    main()
