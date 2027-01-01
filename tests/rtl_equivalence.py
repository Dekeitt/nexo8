"""Differential verification of Nexo8 RTL against its Python ISA reference.

Runs exact, ordered bus/retirement/fault comparison at configurable wait states
on an ideal bus, and again on the SoC's bus with portable RAM and with SPRAM.
Use --reference-only to validate the generated programs without an HDL simulator.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from emulator.nexo8 import Bus, CPU, Fault, ISA, ROM_SIZE
from tools.assemble import assemble


class TraceBus(Bus):
    def __init__(self, rom):
        super().__init__(rom)
        self.events = []

    def read(self, address):
        try:
            value = super().read(address)
        except Fault:
            self.events.append(f"E R {address:04x}")
            raise
        self.events.append(f"B R {address:04x} {value:02x}")
        return value

    def write(self, address, value):
        try:
            super().write(address, value)
        except Fault:
            self.events.append(f"E W {address:04x}")
            raise
        self.events.append(f"B W {address:04x} {value & 255:02x}")


def arch(cpu):
    return f"{cpu.pc:04x} {cpu.sp:04x} {cpu.a:02x} {cpu.x:02x} {int(cpu.z)} {int(cpu.c)}"


def reference(rom):
    bus = TraceBus(rom)
    cpu = CPU(bus)
    names = {code: name for name, (code, _) in ISA.items()}
    coverage = set()
    for _ in range(100_000):
        old_pc = cpu.pc
        start = len(bus.events)
        try:
            cpu.step()
        except Fault as e:
            text = str(e)
            if text.startswith("invalid opcode"):
                code = 2
            elif text == "stack overflow":
                code = 3
            elif text == "stack underflow":
                code = 4
            elif text.startswith(("invalid read", "invalid write")):
                code = 1
            else:
                raise
            bus.events.append(f"F {code} {arch(cpu)}")
            break
        opcode = int(bus.events[start].split()[-1], 16)
        coverage.add(names[opcode])
        bus.events.append(
            f"R {old_pc:04x} {opcode:02x} {arch(cpu)} {int(cpu.halted)}"
        )
        if cpu.halted:
            break
    else:
        raise AssertionError("reference did not terminate")
    return bus.events, cpu, coverage


MEMORY_ALU = ["ADDM", "SUBM", "ANDM", "ORM", "XORM", "CMPM", "ADCM"]


POINTERS = ["LDAP", "STAP", "LDAPX", "STAPX"]


def random_program(seed, memory_alu=False, short=False, stack=False, pointers=False):
    rng = random.Random(seed)
    lines = ["LDX 0", "LDI 0"]
    for at in range(0x20F0, 0x2100, 2) if pointers else ():  # into 2100-21FF, 255 of index included
        lines += [f"LDI {rng.randrange(256)}", f"STA {at:#x}", "LDI 0x21", f"STA {at + 1:#x}"]
    for _ in range(80):
        op = rng.choice(["LDI", "LDX", "ADD", "ADC", "SUB", "AND", "OR",
                         "XOR", "CMP", "INX", "TAX", "TXA", "NOP",
                         "LDA", "STA", "LDAX", "STAX", "stack", "call"]
                        + MEMORY_ALU * memory_alu + ["TSX", "TXS"] * 2 * stack + POINTERS * 2 * pointers)
        if op in ("LDI", "LDX", "ADD", "ADC", "SUB", "AND", "OR", "XOR", "CMP"):
            lines.append(f"{op} {rng.randrange(256)}")
        elif op in ("LDA", "STA", "LDAX", "STAX") or op in MEMORY_ALU:
            if short and op + ".S" in ISA and rng.random() < .7:
                op += ".S"
            first = 0x2100 if pointers and op == "STAX" else 0x2000  # leave the pointers alone
            lines.append(f"{op} {first + rng.randrange(0xF0 if pointers else 0x100):#x}")
        elif op in POINTERS:
            lines.append(f"{op} {rng.randrange(0x20F0, 0x2100, 2):#x}")
        elif op == "stack":
            lines.extend(["PUSH", f"LDI {rng.randrange(256)}", "POP"])
        elif op == "call":
            lines.append("CALL sub")
        else:
            lines.append(op)
    return "\n".join(lines + ["HLT", "sub: PUSH", "XOR 0xff", "POP", "RET"])


def workloads():
    # A branch program exercises taken and untaken cases separately.
    directed = """
        NOP
        LDI 255
        ADD 1
        JNZ bad
        JZ zero
        JMP bad
    zero: ADC 7
        JC bad
        JNC carryclear
        JMP bad
    carryclear: SUB 9
        JZ bad
        JNZ nonzero
        JMP bad
    nonzero: CMP 255
        JNC bad
        JC carryset
        JMP bad
    carryset: AND 15
        OR 128
        XOR 1
        TAX
        TXA
        LDX 2
        STAX 0x2000
        LDI 0
        LDAX 0x2000
        STA 0x2100
        LDA 0x2100
        CALL routine
        LDA 0xff01
        HLT
    routine: PUSH
        LDI 33
        CALL nested
        POP
        RET
    nested: INX
        RET
    bad: .byte 0xff
    """
    yield "directed", assemble(directed), False
    yield "boot", assemble((ROOT / "firmware/hello.asm").read_text()), False
    yield "indexed-wrap", assemble("LDX 1\nLDAX 0xffff\nHLT"), False
    yield "arithmetic256", assemble("LDI 0\nLDX 0\nloop: ADD 1\nINX\nJNZ loop\nHLT"), False
    yield "copy256", assemble("LDX 0\nloop: TXA\nSTAX 0x2000\nINX\nJNZ loop\n"
                              "next: LDAX 0x2000\nSTAX 0x2100\nINX\nJNZ next\nHLT"), False
    yield "ram-execution", assemble("LDI 1\nSTA 0x2000\nJMP 0x2000"), False
    yield "irq-mask-legacy", assemble("EI\nDI\nHLT"), False
    yield "iret-outside", assemble("IRET"), True
    yield "illegal", bytes([0xff]), True
    yield "rom-write", assemble("STA 0"), True
    yield "unmapped-read", assemble("LDA 0x4000"), True
    yield "unmapped-fetch", assemble("JMP 0xff0d"), True
    yield "readonly-mmio", assemble("STA 0xff01"), True
    yield "writeonly-mmio", assemble("LDA 0xff00"), True
    yield "empty-pop", assemble("POP"), True
    yield "empty-ret", assemble("RET"), True
    yield "partial-ret", assemble("PUSH\nRET"), True
    # 8 KiB valid stack, then one more PUSH must fault without a bus write.
    yield "stack-overflow", assemble("loop: PUSH\nJMP loop"), True
    # Fill the stack, free one byte, then CALL (needs two) faults atomically.
    yield "call-overflow", assemble("LDI 32\nLDX 0\nloop: PUSH\nINX\nJNZ loop\n"
                                    "SUB 1\nJNZ loop\nPOP\nCALL 0"), True
    for seed in range(12):
        yield f"random-{seed:02}", assemble(random_program(seed)), False
    # Everything above keeps its M1 position, hence its M1 wait-state seeds.
    # Code in RAM that overwrites the very next byte, already read ahead.
    # RAM: LDI 1 / STA 2005 / <ff, becomes HLT>
    yield "overwrite-next", assemble(
        "LDX 0\nloop: LDAX code\nSTAX 0x2000\nINX\nTXA\nCMP 6\nJNZ loop\n"
        "JMP 0x2000\ncode: .byte 0x10,1,0x12,0x05,0x20,0xff"), False
    # Load n, store n+1, load n+1: the data stream must not return a stale byte.
    yield "overwrite-data", assemble(
        "LDX 0\nloop: LDAX 0x2000\nADD 3\nSTAX 0x2001\nINX\nJNZ loop\nHLT"), False
    # Sequential fetch across the ROM/RAM boundary and past the end of RAM.
    yield "rom-to-ram", assemble("LDI 1\nSTA 0x2000\nJMP 0x1fff").ljust(8192, b"\0"), False
    yield "ram-end-fetch", assemble("JMP 0x3fff"), True
    # The last LDI executes in the same cycle whose fetch fails: A must still be 7.
    yield "execute-into-fault", assemble(
        "LDI 0x10\nSTA 0x3ffe\nLDI 7\nSTA 0x3fff\nLDI 0\nJMP 0x3ffe"), True
    yield "indexed-page", assemble("LDI 7\nLDX 255\nSTAX 0x20ff\nLDI 0\nLDAX 0x20ff\n"
                                   "LDA 0x21fe\nHLT"), False
    yield "atom", assemble((ROOT / "firmware/atom.asm").read_text()), False
    # Read-ahead must follow 1,000 sequential bytes, across every carry.
    yield "straight-line", assemble("NOP\n" * 1000 + "HLT"), False
    for seed in range(12, 40):
        yield f"random-{seed:02}", assemble(random_program(seed)), False
    # Every memory-operand instruction with RAM, ROM and MMIO operands, on both
    # results of each flag. Each operand is stored just before it is used.
    lines = []
    for op in MEMORY_ALU:
        for a, b in ((0x5A, 0xA5), (0xA5, 0x5B), (7, 7), (0, 1)):
            lines += [f"LDI {b}", "STA 0x2345", f"LDI {a}", f"{op} 0x2345", "STA 0x3000",
                      f"{op} table", f"{op} 0xff01"]
    yield "memory-alu", assemble("\n".join(lines + ["HLT", "table: .byte 0x81"])), False
    yield "memory-alu-unmapped", assemble("LDI 5\nADDM 0x4000"), True
    yield "memory-alu-uart", assemble("LDI 5\nCMPM 0xff00"), True
    yield "illegal-27", b"\x27", True
    yield "illegal-2f", b"\x2f", True
    for seed in range(40, 60):
        yield f"random-{seed:02}", assemble(random_program(seed, True)), False
    # ISA v0.3. Every short data form on both results of each flag.
    lines = []
    for op in MEMORY_ALU:
        for a, b in ((0x5A, 0xA5), (0xA5, 0x5B), (7, 7), (0, 1)):
            lines += [f"LDI {b}", "STA.S 0x20c3", f"LDI {a}", f"{op}.S 0x20c3", "STA 0x3000",
                      "LDA.S 0x20c3"]
    yield "short-data", assemble("\n".join(lines + ["HLT"])), False
    # The directed program with short jumps, and a jump that is the last byte of a page,
    # or whose operand is: the page is that of the operand, not of the next opcode.
    yield "short-directed", assemble(".compact\n" + directed), False
    for place in range(0xFC, 0x101):
        rom = bytearray(0x120)
        rom[0:3] = assemble(f"JMP {place:#x}")
        for page in (0, 1):
            rom[page * 256 + 16:page * 256 + 19] = assemble(f"LDI {page + 1}\nHLT")
        rom[place:place + 2] = assemble(f"JMP.S {(place + 1 & 0x100) + 16:#x}", origin=place, max_size=2)
        yield f"short-page-{place:x}", bytes(rom), False
    # Not taken with either flag, taken with either flag, across random data.
    for op, value in (("JZ", 0), ("JZ", 1), ("JNZ", 0), ("JNZ", 1)):
        yield f"short-{op}-{value}", assemble(
            f"LDI {value}\n{op}.S there\nLDI 9\nHLT\nthere: LDI 8\nHLT"), False
    for op, value in (("JC", 5), ("JC", 6), ("JNC", 5), ("JNC", 6)):
        yield f"short-{op}-{value}", assemble(
            f"LDI 5\nCMP {value}\n{op}.S there\nLDI 9\nHLT\nthere: LDI 8\nHLT"), False
    # A short store that overwrites the instruction after it, already read ahead.
    yield "short-overwrite", assemble(
        "LDX 0\nloop: LDAX code\nSTAX 0x2000\nINX\nTXA\nCMP 5\nJNZ loop\n"
        "JMP 0x2000\ncode: .byte 0x10,1,0x52,0x04,0xff"), False
    for seed in range(60, 80):
        yield f"random-{seed:02}", assemble(random_program(seed, True, True)), False
    # ISA v0.4. SP set from an X still being computed, and used by the next instruction.
    yield "stack-pointer", assemble(
        "CALL sub\nTSX\nTXS\nTSX\nLDX 0x80\nTXS\nPUSH\nTSX\nLDI 0x40\nTAX\nTXS\nTSX\nTXA\n"
        "STA 0x3f41\nLDI there\nSTA 0x3f40\nLDI 0\nLDX 0x40\nTXS\nPOP\nLDX 0x3f\nINX\nTXS\n"
        "LDI 0\nSTA 0x3f41\nTXS\nRET\nHLT\nthere: LDX 0\nTXS\nPUSH\nCALL sub\nTSX\nLDX 255\nTXS\n"
        "POP\nTSX\nHLT\nsub: TSX\nTXA\nPUSH\nPOP\nRET"), False
    for x, op in ((0xFF, "RET"), (0, "POP"), (0xFF, "PUSH"), (1, "CALL there")):
        yield f"stack-edge-{op[:4]}", assemble(f"LDX {x}\nTXS\n{op}\nthere: TSX\nHLT"), op == "RET"
    for seed in range(80, 100):
        yield f"random-{seed:02}", assemble(random_program(seed, True, True, True)), False
    # ISA v0.5. Pointers to RAM, ROM and MMIO, with a carry from X and around 65535, and one
    # that points to itself. TSX shares its low bits with LDAP: both, one after the other.
    def through(op, target, *before):
        return "\n".join([f"LDI {target & 255}", "STA 0x20fe", f"LDI {target >> 8}", "STA 0x20ff", *before, f"{op} 0x20fe", "TSX", "HLT",
                          "sub: RET"])
    for op, target, x in (("LDAP", 0x0003, 9), ("LDAPX", 0x20FF, 255), ("LDAPX", 0xFFFF, 1), ("LDAP", 0xFF01, 9),
                          ("STAP", 0x20FE, 9), ("STAP", 0x20FF, 9), ("STAPX", 0x21FF, 1), ("STAPX", 0xFEFF, 1),
                          ("LDAP", 0x4000, 9), ("STAP", 0x0000, 9), ("STAPX", 0x3FFF, 1)):
        yield (f"pointer-{op}-{target:x}", assemble(through(op, target, f"LDX {x}", "LDI 0xa5")),
               (target, x) in ((0x4000, 9), (0, 9), (0x3FFF, 1)))
    # X and A still being computed when the pointer is used; then the next byte of code is overwritten.
    yield "pointer-chain", assemble(
        "LDI 0\nSTA 0x2040\nLDI 0x21\nSTA 0x2041\nLDX 254\nINX\nSTAPX 0x2040\nLDI 0x20\nLDAPX 0x2040\nTAX\nSTAPX 0x2040\n"
        "LDAPX 0x2040\nADD 1\nSTAP 0x2040\nLDAP 0x2040\nTXA\nHLT"), False
    yield "pointer-overwrite", assemble(
        "LDX 0\nloop: LDAX code\nSTAX 0x2000\nINX\nTXA\nCMP 8\nJNZ loop\n"
        "JMP 0x2000\ncode: .byte 0x10,1,0x5a,0x06,0xff,0xff,0x04,0x20"), False
    for seed in range(100, 130):
        yield f"random-{seed:02}", assemble(random_program(seed, True, True, True, True)), False


def write_rom(path, rom):
    path.write_text("\n".join(f"{n:02x}" for n in rom.ljust(ROM_SIZE, b"\0")) + "\n")


def simulate(executable, rom_file, wait, seed):
    proc = subprocess.run(
        ["vvp", str(executable), f"+ROM={rom_file}", f"+WAIT={wait}",
         f"+SEED={seed}", "+LIMIT=1000000"],
        text=True, capture_output=True, timeout=60, check=False,
    )
    if proc.returncode:
        raise AssertionError(proc.stdout[-4000:] + proc.stderr[-4000:])
    events, stats = [], None
    for line in proc.stdout.splitlines():
        # Ignore simulator notices, never ignore a malformed trace line.
        if line.startswith(("B ", "E ", "R ", "F ")):
            events.append(re.sub(r"\s+", " ", line.strip()).upper())
        elif line.startswith("C "):
            if stats is not None:
                raise AssertionError("duplicate counters")
            stats = tuple(map(int, line.split()[1:]))
    if stats is None or len(stats) != 6:
        raise AssertionError("simulation produced no valid counters\n" + proc.stdout[-2000:])
    return events, stats


def compare(name, expected, actual):
    want = [e.upper() for e in expected]
    if want == actual:
        return
    index = next((i for i, (a, b) in enumerate(zip(want, actual)) if a != b),
                 min(len(want), len(actual)))
    raise AssertionError(f"{name}: mismatch at event {index}\n"
                         f"reference: {want[max(0,index-2):index+3]}\n"
                         f"RTL:       {actual[max(0,index-2):index+3]}\n"
                         f"lengths: {len(want)}, {len(actual)}")


SOC = ("rtl/soc/uart_tx.sv", "rtl/soc/uart_rx.sv", "rtl/soc/timer.sv",
       "rtl/soc/memory.sv", "rtl/soc/bus.sv")


def build(directory, core=("rtl/alu.sv", "rtl/cpu.sv")):
    """Compile the ideal-bus bench."""
    executable = Path(directory) / "bus.vvp"
    iverilog("tb_cpu", executable, *core, "rtl/tb_cpu.sv")
    return executable


def build_soc(executable, rom_file, spram=0, core=("rtl/alu.sv", "rtl/cpu.sv"), soc=SOC):
    """Compile the SoC bench. The ROM image is a parameter, hence fixed here."""
    port = ["-DGPU_PORT"] if any("gpu_ready" in (ROOT / f).read_text() for f in soc) else []
    iverilog("tb_system", executable, f'-Ptb_system.ROM_FILE="{rom_file}"',
             f"-Ptb_system.USE_SPRAM={spram}", *port, *core, *soc,
             "rtl/soc/tb_spram_model.sv", "rtl/tb_system.sv")
    return executable


def iverilog(top, executable, *arguments):
    proc = subprocess.run(["iverilog", "-g2012", "-s", top, "-o", str(executable),
                           *map(str, arguments)], cwd=ROOT, capture_output=True, text=True)
    if proc.returncode:
        raise AssertionError(proc.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-only", action="store_true")
    parser.add_argument("--wait", nargs="+", type=int, default=[0, 3, 7])
    args = parser.parse_args()
    if not args.reference_only and not all(shutil.which(x) for x in ("iverilog", "vvp")):
        parser.error("Icarus Verilog (iverilog + vvp) required")
    if any(w < 0 or w > 100 for w in args.wait):
        parser.error("wait must be 0..100")
    coverage = set()
    jobs = []
    bus_seed = 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        ideal = None if args.reference_only else build(tmp)
        for name, rom, should_fault in workloads():
            expected, cpu, tested = reference(rom)
            coverage |= tested
            assert expected[-1].startswith("F ") == should_fault, name
            assert cpu.halted != should_fault, name
            if name == "directed":
                assert cpu.a == 1 and cpu.x == 3 and cpu.sp == 0x4000
                assert cpu.c is True
            if name == "boot":
                assert cpu.bus.output == b"NEXO8 BOOT\n"
            if name == "execute-into-fault":
                assert cpu.a == 7 and not cpu.z
            if name.startswith("memory-alu-"):
                assert cpu.a == 5 and not cpu.z and not cpu.c
            if name.startswith("short-page-"):
                assert cpu.a == (1 if name < "short-page-ff" and len(name) == 13 else 2), name
            if name == "copy256":
                assert cpu.bus.ram[256:512] == bytes(range(256))
            if args.reference_only:
                print(f"REFERENCE {name}: {cpu.retired} retired, {len(expected)} events")
                continue
            rom_file = tmp / f"{name}.hex"
            write_rom(rom_file, rom)
            for wait in args.wait:
                bus_seed += 1
                jobs.append(("bus", name, rom_file, wait, bus_seed, expected, cpu))
            for bench in ("sram", "spram"):
                jobs.append((bench, name, rom_file, 0, 1, expected, cpu))

        def run(job):
            bench, name, rom_file, wait, seed, expected, cpu = job
            executable = ideal if bench == "bus" else build_soc(
                tmp / f"{bench}-{name}.vvp", rom_file, int(bench == "spram"))
            actual, stats = simulate(executable, rom_file, wait, seed)
            label = f"{bench}/{name}/wait={wait}"
            compare(label, expected, actual)
            cycles, retired, reads, writes, stalls, idle = stats
            assert (retired, reads, writes) == (cpu.retired, cpu.bus.reads, cpu.bus.writes)
            errors = sum(e.startswith("E ") for e in expected)
            assert cycles == reads + writes + errors + stalls + idle
            assert idle == 0, f"{label}: the core left the bus idle"
            if bench == "bus" and wait == 0:
                assert stalls == 0, f"{label}: unexpected stalls"
            if bench != "bus" and name == "straight-line":
                assert stalls == 1, f"{label}: read-ahead lost the stream"
            return (f"PASS {bench:5} {name:16} wait={wait:2} cycles={cycles:7} "
                    f"retired={retired:6} rd={reads:6} wr={writes:5} stalls={stalls:6}")

        def undefined(opcode):
            """Stops at once with fault 2, without touching the bus again."""
            rom_file = tmp / f"undefined-{opcode:02x}.hex"
            write_rom(rom_file, bytes([opcode]))
            expected = reference(bytes([opcode]))[0]
            assert expected[-1].startswith("F 2 "), f"{opcode:02x}"
            compare(f"undefined {opcode:02x}", expected, simulate(ideal, rom_file, 0, 1)[0])

        illegal = set(range(256)) - {code for code, _ in ISA.values()}
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            for line in pool.map(run, jobs):
                print(line)
            if not args.reference_only:
                list(pool.map(undefined, illegal))
                print(f"PASS all {len(illegal)} undefined opcodes stop the core")
    assert coverage == set(ISA) - {"WFE", "IRET"}, f"missing opcode coverage: {set(ISA)-coverage}"
    print(f"Opcode retirement coverage: {len(coverage)}/{len(ISA)} (WFE/IRET exercised by event suite)")
    if not args.reference_only:
        print(f"PASS: {len(jobs)} full differential simulations")


if __name__ == "__main__":
    main()
