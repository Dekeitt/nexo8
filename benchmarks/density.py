"""What each version of the ISA saves on real code, and what others would save.

Three programs: Atom (firmware/atom.asm), NexoOS (os/nexoos.asm) in the session of
tests/os_integration.py, and Snake (os/apps/snake.asm) in the game of
tests/apps_integration.py, without the monitor that loads it. The first table is measured: the same source, executed. NexoOS
and Snake are read from Git, so a full clone is needed. The second table prices encodings on ISA v0.2 without executing them. On this core one byte
fetched or one access is one cycle, so cycles exclude memory waits and the UART.
"""
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from emulator.nexo8 import DATA_PAGE, DECODE, JUMPS, Bus, CPU
from emulator.nexo8_os import MonitorBus
from apps_integration import play
from benchmarks.v01 import lower, v02
from os_integration import session
from tools.assemble import assemble, assemble_with_labels
from tools.play import APP_ORIGIN, APP_SIZE, Player

GAME = play(3)[0]
BEFORE = "34b0cdb"  # the last version whose programs changed their own code to reach an address
POINTERS = "c44f65c"  # the same programs with pointers, and no other change
FRAM = "820df28"  # the same, with the CRC and the bursts of the FRAM controller
DATA = {"LDA", "STA", "ADDM", "SUBM", "ANDM", "ORM", "XORM", "CMPM", "ADCM"}


class Counting(CPU):
    """Counts how many times each instruction runs, and the bus cycles of an address range."""
    def __init__(self, bus, start=0):
        super().__init__(bus)
        self.times, self.start, self.cycles = Counter(), start, 0

    def step(self):
        pc, before, counted = self.pc, self.bus.reads + self.bus.writes, not self.sleeping
        super().step()
        if pc >= self.start:
            self.times[pc] += counted
            self.cycles += self.bus.reads + self.bus.writes - before


def profile(source, program):
    """Instructions [(address, name, operand, length)], and the CPU that executed them."""
    lines, count = [], 0
    for line in source.splitlines():
        code = re.sub(r"^\s*\w+:", "", line.split(";")[0]).strip()
        if code and code[0] != "." and "=" not in code:
            if ":" in line.split(";")[0]:
                raise ValueError(f"label and instruction in one line: {line}")
            lines.append(f"site_{count}:")
            count += 1
        lines.append(line)
    image, labels = assemble_with_labels(
        "\n".join(lines), origin=APP_ORIGIN if program == "Snake" else 0, max_size=APP_SIZE)
    code = []
    for n in range(count):
        pc = labels[f"site_{n}"]
        at = pc - (APP_ORIGIN if program == "Snake" else 0)
        name, width = DECODE[image[at]]
        code.append((pc, name, int.from_bytes(image[at + 1:at + 1 + width], "little"), 1 + width))
    if program == "Snake":
        player = Player(image, cpu=lambda bus: Counting(bus, APP_ORIGIN))
        for key in GAME:
            if key:
                player.cpu.bus.incoming.append(key)
                player.settle()
            player.frame()
        return code, player.cpu, bytes(player.gpu.vram)
    app = assemble((ROOT / "os/apps/hello.asm").read_text(), origin=0x2100, max_size=255)
    cpu = Counting(MonitorBus(image, session(app)) if program == "NexoOS" else Bus(image))
    while not cpu.halted:
        cpu.step()
        if program == "NexoOS":
            cpu.bus.update_ticks(cpu.retired // 100)
    return code, cpu, bytes(cpu.bus.output)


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
    paths = {"Atom": "firmware/atom.asm", "NexoOS": "os/nexoos.asm", "Snake": "os/apps/snake.asm"}
    def old(commit):
        return {name: subprocess.run(["git", "show", f"{commit}:{path}"], cwd=ROOT, text=True, check=True,
                                     capture_output=True).stdout for name, path in paths.items()}
    sources, pointers, fram = old(BEFORE), old(POINTERS), old(FRAM)
    old, routines = lower(sources["Atom"])
    versions = [("Atom", "v0.1", old)] + [(name, isa, text) for name, source in sources.items()
                                          for isa, text in (("v0.2", v02(source)), ("v0.3", source),
                                                            ("v0.5", pointers[name]),
                                                            ("fram", fram[name]))
                                          if name != "Atom" or isa < "v0.5" and isa != "fram"]  # no addresses to compute
    results, outputs, before = {}, {}, {}
    print("Measured (Atom on the W65C02: 498 B with its data)")
    print(f"{'program':8}{'ISA':6}{'code B':>7}{'instructions':>14}{'cycles':>9}{'code':>8}{'cycles':>8}")
    for program, isa, source in versions:
        code, cpu, output = results[program, isa] = profile(source, program)
        size = sum(site[3] for site in code) + (routines if isa == "v0.1" else 0)
        # The clock of NexoOS advances with instructions: pointers need fewer.
        output = re.sub(rb"[0-9A-F]{4} ms", b"", output) if program == "NexoOS" else output
        assert output == outputs.setdefault(program, output)
        change = "" if program not in before else "".join(
            f"{100 * now / then - 100:7.1f}%" for now, then in zip((size, cpu.cycles), before[program]))
        print(f"{program:8}{isa:6}{size:7}{sum(cpu.times.values()):14}{cpu.cycles:9} {change}")
        before[program] = size, cpu.cycles

    print(f"\n{'Priced on v0.2 (* now in v0.3)':30}" + "".join(
        f"{p + ' sites':>13}{'bytes':>8}{'cycles':>8}" for p in sources))
    columns = {p: (candidates(results[p, "v0.2"][0]), *results[p, "v0.2"][:2]) for p in sources}
    for name in columns["Atom"][0]:
        text = f"{name:30}"
        for sites, code, cpu in columns.values():
            saved, size = sites[name], sum(site[3] for site in code)
            text += (f"{len(saved):13}{-100 * sum(s[0] for s in saved) / size:7.1f}%"
                     f"{-100 * sum(s[1] * cpu.times[s[2]] for s in saved) / cpu.cycles:7.1f}%")
        print(text)


if __name__ == "__main__":
    main()
