"""What the v0.1 ISA costs on real operating-system code (firmware/atom.asm).

Counts executed instructions and prices encodings that do NOT exist: the ISA is
unchanged. On the current core one byte fetched or one access is one cycle, so
bytes and accesses saved are cycles saved, before any memory wait.
"""
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from emulator.nexo8 import Bus, CPU, DECODE
from tools.assemble import assemble_with_labels

DATA_PAGE = range(0x2000, 0x2100)
BRANCHES = {"JMP", "JZ", "JNZ", "JC", "JNC"}
MEMORY = {"LDA", "STA", "LDAX", "STAX"}


def decode(memory, pc):
    name, width = DECODE[memory[pc]]
    return name, int.from_bytes(memory[pc + 1:pc + 1 + width], "little"), 1 + width


def profile():
    image, labels = assemble_with_labels((ROOT / "firmware/atom.asm").read_text())
    static, pc = {}, 0
    while pc < labels["code_end"]:
        static[pc] = decode(image, pc)
        pc += static[pc][2]
    cpu = CPU(Bus(image))
    executed = Counter()
    while not cpu.halted:
        executed[cpu.pc] += 1
        cpu.step()
    return static, executed, cpu, labels


def savings():
    """name -> (sites, bytes saved, cycles saved), over disjoint instructions."""
    static, executed, cpu, labels = profile()
    result = {}
    # The start-up loop that copies the stubs is priced once, with the stubs.
    loop = [pc for pc in static if pc < labels["copy_stubs"] + 13]
    code = {pc: ins for pc, ins in static.items() if pc not in loop}

    def price(label, chosen, saved_bytes, saved_cycles):
        result[label] = (len(chosen), len(chosen) * saved_bytes,
                         sum(executed[pc] for pc in chosen) * saved_cycles)

    # LDA/STA/LDAX/STAX with a one-byte address inside the variables' page.
    price("short data address",
          [pc for pc, (op, arg, _) in code.items() if op in MEMORY and arg in DATA_PAGE], 1, 1)
    # One signed byte from the next instruction. Shrinking code only helps reach.
    price("relative branch",
          [pc for pc, (op, arg, size) in code.items()
           if op in BRANCHES and -128 <= arg - (pc + size) <= 127], 1, 1)
    # CALL stub (3+2 cycles), op #imm (2), RET (1+2) = 10 become opcode,
    # address, read = 3. The stubs and the loop that copies them disappear too.
    calls = [pc for pc, (op, arg, _) in static.items() if op == "CALL" and arg in DATA_PAGE]
    price("ALU with memory", calls, 1, 7)
    cost = sum(executed[pc] * (static[pc][2] + (static[pc][0] in MEMORY)) for pc in loop)
    count, size, cycles = result["ALU with memory"]
    result["ALU with memory"] = (count, size + 15 + sum(static[pc][2] for pc in loop),
                                 cycles + cost)
    return result, static, executed, cpu, labels


def main():
    result, static, executed, cpu, labels = savings()
    size, cycles = labels["code_end"] + 15, cpu.bus.reads + cpu.bus.writes
    fetched = sum(executed[pc] * static[pc][2] for pc in static)
    print(f"code {labels['code_end']} B + 15 B of RAM stubs, {len(static)} instructions; "
          f"AtomOS H01 on W65C02: 498 B whole")
    print(f"run: {cpu.retired} instructions, {cycles} bus cycles "
          f"({fetched} of them instruction bytes from ROM)\n")
    print(f"{'hypothetical encoding':22} {'sites':>5} {'bytes':>6} {'%':>5} {'cycles':>7} {'%':>5}")
    total = [0, 0]
    for name, (count, saved, faster) in result.items():
        total[0] += saved
        total[1] += faster
        print(f"{name:22} {count:5} {-saved:6} {-100*saved/size:5.1f} "
              f"{-faster:7} {-100*faster/cycles:5.1f}")
    print(f"{'all three':22} {'':5} {-total[0]:6} {-100*total[0]/size:5.1f} "
          f"{-total[1]:7} {-100*total[1]/cycles:5.1f}")
    mix = Counter()
    for pc, times in executed.items():
        name = static[pc][0] if pc in static else "RAM stub"
        mix[name] += times
    print("\nexecuted: " + ", ".join(f"{n} {100*k/cpu.retired:.0f}%" for n, k in mix.most_common(8)))


if __name__ == "__main__":
    main()
