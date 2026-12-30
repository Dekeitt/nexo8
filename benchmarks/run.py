"""Reproducible, functional reference counts (not actual CPU cycles)."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from emulator.nexo8 import CPU, Bus
from tools.assemble import assemble


def main():
    workloads = [
        ("boot", (ROOT / "firmware/hello.asm").read_text()),
        ("256-adds", "LDI 0\nLDX 0\nloop: ADD 1\nINX\nJNZ loop\nHLT"),
        ("256-byte-copy", "LDX 0\nloop: LDAX 0x2000\nSTAX 0x2100\nINX\nJNZ loop\nHLT"),
    ]
    print(f"{'workload':17} {'ROM B':>6} {'instructions':>13} {'reads':>8} {'writes':>8}")
    for name, source in workloads:
        rom = assemble(source)
        cpu = CPU(Bus(rom))
        if name == "256-byte-copy":
            cpu.bus.ram[:256] = bytes(range(256))
        cpu.run()
        if name == "boot":
            assert cpu.bus.output == b"NEXO8 BOOT\n"
        elif name == "256-adds":
            assert (cpu.a, cpu.x, cpu.c) == (0, 0, True)
        else:
            assert cpu.bus.ram[256:512] == bytes(range(256))
        print(f"{name:17} {len(rom):6} {cpu.retired:13} {cpu.bus.reads:8} {cpu.bus.writes:8}")


if __name__ == "__main__":
    main()
