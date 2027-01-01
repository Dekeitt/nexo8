"""ISA reference model, NOT a cycle-accurate or power model."""
from dataclasses import dataclass, field
from pathlib import Path
import argparse
import sys

ROM_SIZE = 0x2000
RAM_BASE = 0x2000
RAM_END = 0x4000
TX = 0xFF00
STATUS = 0xFF01

# mnemonic: (opcode, operand bytes)
ISA = {
    "NOP": (0x00, 0), "HLT": (0x01, 0),
    "WFE": (0x02, 0), "EI": (0x03, 0), "DI": (0x04, 0), "IRET": (0x05, 0),
    "TXS": (0x06, 0), "TSX": (0x19, 0),
    "LDI": (0x10, 1), "LDA": (0x11, 2), "STA": (0x12, 2),
    "LDX": (0x13, 1), "INX": (0x14, 0), "LDAX": (0x15, 2),
    "STAX": (0x16, 2), "TAX": (0x17, 0), "TXA": (0x18, 0),
    "ADD": (0x20, 1), "SUB": (0x21, 1), "AND": (0x22, 1),
    "OR": (0x23, 1), "XOR": (0x24, 1), "CMP": (0x25, 1),
    "ADC": (0x26, 1),
    # The same operations with the byte at a 16-bit address: opcode + 8.
    "ADDM": (0x28, 2), "SUBM": (0x29, 2), "ANDM": (0x2A, 2),
    "ORM": (0x2B, 2), "XORM": (0x2C, 2), "CMPM": (0x2D, 2),
    "ADCM": (0x2E, 2), "JMP": (0x30, 2), "JZ": (0x31, 2),
    "JNZ": (0x32, 2), "JC": (0x33, 2), "JNC": (0x34, 2),
    "CALL": (0x35, 2), "RET": (0x36, 0), "PUSH": (0x37, 0),
    "POP": (0x38, 0),
}
# Short forms: opcode + 0x40 and only the low byte of the address. The high one is
# that of the data page or, in a jump, that of the operand's own address.
DATA_PAGE = 0x20
JUMPS = ("JMP", "JZ", "JNZ", "JC", "JNC")
ISA |= {name + ".S": (ISA[name][0] | 0x40, 1) for name in (
    "LDA", "STA", "ADDM", "SUBM", "ANDM", "ORM", "XORM", "CMPM", "ADCM", *JUMPS)}
# Through a pointer: its low byte is at an even address of the data page, the high one next.
POINTERS = ("LDAP", "STAP", "LDAPX", "STAPX")
ISA |= {"LDAP": (0x59, 1), "STAP": (0x5A, 1), "LDAPX": (0x5D, 1), "STAPX": (0x5E, 1)}
DECODE = {opcode: (name, width) for name, (opcode, width) in ISA.items()}


class Fault(RuntimeError):
    """Architectural or execution-budget fault."""


@dataclass
class Bus:
    rom: bytes
    ram: bytearray = field(default_factory=lambda: bytearray(RAM_END - RAM_BASE))
    output: bytearray = field(default_factory=bytearray)
    reads: int = 0
    writes: int = 0

    def __post_init__(self):
        if len(self.rom) > ROM_SIZE:
            raise ValueError("ROM image exceeds 8 KiB")
        self.rom = bytes(self.rom).ljust(ROM_SIZE, b"\0")

    @property
    def event_pending(self):
        return False

    def read(self, address: int) -> int:
        if 0 <= address < ROM_SIZE:
            value = self.rom[address]
        elif RAM_BASE <= address < RAM_END:
            value = self.ram[address - RAM_BASE]
        elif address == STATUS:
            value = 1
        else:
            raise Fault(f"invalid read at {address:04x}")
        self.reads += 1
        return value

    def write(self, address: int, value: int):
        value &= 0xFF
        if RAM_BASE <= address < RAM_END:
            self.ram[address - RAM_BASE] = value
        elif address == TX:
            self.output.append(value)
        else:
            raise Fault(f"invalid write at {address:04x}")
        self.writes += 1


@dataclass
class CPU:
    bus: Bus
    a: int = 0
    x: int = 0
    pc: int = 0
    sp: int = RAM_END
    z: bool = False
    c: bool = False
    halted: bool = False
    retired: int = 0
    sleeping: bool = False
    irq_enabled: bool = False
    irq_active: bool = False
    irq_scheduled: bool = False
    shadow: tuple | None = None

    def enter_irq(self):
        self.shadow = (self.pc, self.a, self.x, self.z, self.c)
        self.pc = 0x000f
        self.irq_enabled = False
        self.irq_active = True
        self.irq_scheduled = False

    def fetch(self) -> int:
        value = self.bus.read(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        return value

    def push(self, value: int):
        if not RAM_BASE < self.sp <= RAM_END:
            raise Fault("stack overflow")
        self.sp -= 1
        self.bus.write(self.sp, value)

    def pop(self) -> int:
        if not RAM_BASE <= self.sp < RAM_END:
            raise Fault("stack underflow")
        value = self.bus.read(self.sp)
        self.sp += 1
        return value

    def set_a(self, value: int):
        self.a = value & 0xFF
        self.z = self.a == 0

    def set_x(self, value: int):
        self.x = value & 0xFF
        self.z = self.x == 0

    def step(self):
        if self.halted:
            return
        if self.sleeping:
            if not self.bus.event_pending:
                return
            self.sleeping = False
            self.irq_scheduled = self.irq_enabled and not self.irq_active
        if self.irq_scheduled:
            self.enter_irq()
        origin = self.pc
        opcode = self.fetch()
        if opcode not in DECODE:
            raise Fault(f"invalid opcode {opcode:02x} at {origin:04x}")
        op, width = DECODE[opcode]
        operand_page = self.pc >> 8
        arg = sum(self.fetch() << (8 * i) for i in range(width))

        if op.endswith(".S"):
            op, opcode = op[:-2], opcode & ~0x40
            arg |= (operand_page if op in JUMPS else DATA_PAGE) << 8
        elif op in POINTERS:
            low = DATA_PAGE << 8 | arg
            arg = self.bus.read(low) | self.bus.read(low | 1) << 8
            op = op.replace("P", "", 1)
        if 0x28 <= opcode <= 0x2E:
            op, arg = op[:-1], self.bus.read(arg)

        if op == "NOP":
            pass
        elif op == "HLT":
            self.halted = True
        elif op == "WFE":
            self.sleeping = True
        elif op == "EI":
            if not self.irq_active:
                self.irq_enabled = True
        elif op == "DI":
            self.irq_enabled = False
        elif op == "IRET":
            if not self.irq_active:
                raise Fault(f"invalid opcode {opcode:02x} at {origin:04x} (outside IRQ)")
            self.pc, self.a, self.x, self.z, self.c = self.shadow
            self.shadow = None
            self.irq_active = False
            self.irq_enabled = True
        elif op == "LDI":
            self.set_a(arg)
        elif op == "LDA":
            self.set_a(self.bus.read(arg))
        elif op == "STA":
            self.bus.write(arg, self.a)
        elif op == "LDX":
            self.set_x(arg)
        elif op == "INX":
            self.set_x(self.x + 1)
        elif op == "LDAX":
            self.set_a(self.bus.read((arg + self.x) & 0xFFFF))
        elif op == "STAX":
            self.bus.write((arg + self.x) & 0xFFFF, self.a)
        elif op == "TAX":
            self.set_x(self.a)
        elif op == "TXA":
            self.set_a(self.x)
        elif op == "TSX":
            self.set_x(self.sp)
        elif op == "TXS":  # always in the last page of RAM; no flags
            self.sp = 0x3F00 | self.x
        elif op in ("ADD", "ADC"):
            total = self.a + arg + (int(self.c) if op == "ADC" else 0)
            self.c = total > 0xFF
            self.set_a(total)
        elif op == "SUB":
            self.c = self.a >= arg
            self.set_a(self.a - arg)
        elif op == "AND":
            self.set_a(self.a & arg)
        elif op == "OR":
            self.set_a(self.a | arg)
        elif op == "XOR":
            self.set_a(self.a ^ arg)
        elif op == "CMP":
            self.c = self.a >= arg
            self.z = self.a == arg
        elif op in ("JMP", "JZ", "JNZ", "JC", "JNC"):
            take = {"JMP": True, "JZ": self.z, "JNZ": not self.z,
                    "JC": self.c, "JNC": not self.c}[op]
            if take:
                self.pc = arg
        elif op == "CALL":
            if self.sp < RAM_BASE + 2:
                raise Fault("stack overflow")
            self.push(self.pc >> 8)
            self.push(self.pc & 0xFF)
            self.pc = arg
        elif op == "RET":
            if self.sp > RAM_END - 2:
                raise Fault("stack underflow")
            low, high = self.pop(), self.pop()
            self.pc = low | (high << 8)
        elif op == "PUSH":
            self.push(self.a)
        elif op == "POP":
            self.set_a(self.pop())
        else:
            raise AssertionError(op)
        self.retired += 1
        # Sample only at retirement, not during bus operations. IRET defers
        # retrigger until another instruction retires, and WFE samples on wake.
        self.irq_scheduled = (op not in ("IRET", "HLT", "WFE", "DI") and
                              self.irq_enabled and not self.irq_active and self.bus.event_pending)

    def run(self, max_steps: int = 100_000):
        for _ in range(max_steps):
            if self.halted:
                return
            self.step()
        if not self.halted:
            raise Fault(f"instruction budget exhausted ({max_steps})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--max-steps", type=int, default=100_000)
    args = parser.parse_args()
    cpu = CPU(Bus(args.rom.read_bytes()))
    try:
        cpu.run(args.max_steps)
    except Fault as e:
        parser.exit(1, f"CPU fault: {e}\n")
    sys.stdout.buffer.write(cpu.bus.output)
    sys.stdout.flush()
    print(f"retired={cpu.retired} reads={cpu.bus.reads} writes={cpu.bus.writes}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
