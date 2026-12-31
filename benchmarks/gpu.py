"""The same picture drawn by the CPU alone and with Nexo2D, on the real RTL.

    python3 benchmarks/gpu.py

Both programs must leave the video memory that the emulator predicts. The CPU
versions are unrolled by hand. The display is on and showing two layers and 64
sprite entries, so the painter takes its share of memory in both cases.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from emulator.gpu import GraphicsBus
from emulator.nexo8 import CPU
from soc_integration import run
from tools.assemble import assemble
from tools.rom_image import rom_text

SOURCES = ["rtl/alu.sv", "rtl/cpu.sv", "rtl/soc/uart_tx.sv", "rtl/soc/uart_rx.sv",
           "rtl/soc/timer.sv", "rtl/soc/memory.sv", "rtl/soc/bus.sv", "rtl/gpu/vram.sv",
           "rtl/gpu/gpu.sv", "rtl/gpu/tb_gpu_system.sv"]
TEXT, TILES, CANVAS = 0x4000, 0x8000, 0xA000


def store(pairs):
    return "".join(f" LDI {value & 255}\n STA {address}\n" for address, value in pairs)


def block(mode, target, width, height, source=0, source_skip=0, target_skip=0, fill=0):
    """Only the registers that this kind of move needs."""
    out = [(0xFE16, target), (0xFE17, target >> 8), (0xFE18, width), (0xFE19, height),
           (0xFE1B, target_skip)]
    out += [(0xFE1C, fill), (0xFE1D, fill >> 8)] if mode & 1 else [
        (0xFE14, source), (0xFE15, source >> 8), (0xFE1A, source_skip)]
    return store(out + [(0xFE1E, mode)])


# Sprites are parked below the screen; both layers are on.
SETUP = (" LDX 0\n LDI 240\npark: STAX 0xbf00\n INX\n INX\n INX\n INX\n JNZ park\n" +
         store([(0xFE02, 0x10), (0xFE03, 0x88), (0xFE04, 8), (0xFE05, 0x7F), (0xFE06, 3),
                (0xFE07, 0), (0xFE08, 0), (0xFE09, 0), (0xFE0A, 0), (0xFE0B, 0),
                (0xFE01, 0), (0xFE00, 0x2F)]))


def rows(count, line):
    return "".join(line.format(*(base + n * 128 for base in (TEXT, TEXT + 128)))
                   for n in range(count))


def tasks():
    put, move = " STAX {0}\n", " LDAX {1}\n STAX {0}\n"
    next_byte = " INX\n TXA\n CMP 80\n JNZ k\n"
    noise = " LDX 0\nseed: TXA\n" + "".join(
        f" ADD {37 + 2*n}\n STAX {0x2000 + 256*n}\n" for n in range(16)) + " INX\n JNZ seed\n"
    letters = " LDX 0\nseed: TXA\n" + "".join(
        f" ADD 3\n STAX {TEXT + 256*n}\n" for n in range(15)) + " INX\n JNZ seed\n"
    yield ("Borrar texto 40×30", "",
           " LDX 0\nk: LDI 32\n" + rows(30, put) + " INX\n LDI 15\n" + rows(30, put) + next_byte,
           block(1, TEXT, 40, 30, target_skip=24, fill=0x0F20))
    yield ("Subir una línea de texto 40×29", letters,
           " LDX 0\nk:\n" + rows(29, move) + next_byte,
           block(0, TEXT, 40, 29, TEXT + 128, 24, 24))
    yield ("Cargar 4 KiB desde la RAM", noise,
           " LDX 0\nk:\n" + "".join(f" LDAX {0x2000 + 256*n}\n STAX {TILES + 256*n}\n"
                                    for n in range(16)) + " INX\n JNZ k\n",
           block(0, TILES, 0, 8, 0x2000))
    # 128 bytes of 4-bit pixels; colour 0 keeps the background. The CPU looks up
    # a mask per byte in ROM.
    masks = "masks: .byte " + ",".join(
        str((15 if not b & 15 else 0) | (240 if not b >> 4 else 0)) for b in range(256)) + "\n"
    yield ("Imagen 16×16 con transparencia", noise + " JMP go\n" + masks + "go:\n"
           " LDX 0\nmix: TXA\n AND 113\n STAX 0x3000\n INX\n JNZ mix\n",
           " LDX 0\nk: TXA\n STA 0x3e00\n LDAX 0x3000\n STA 0x3e01\n TAX\n LDAX masks\n"
           f" STA 0x3e02\n LDA 0x3e00\n TAX\n LDAX {CANVAS}\n ANDM 0x3e02\n ORM 0x3e01\n"
           f" STAX {CANVAS}\n INX\n TXA\n CMP 128\n JNZ k\n",
           block(2, CANVAS, 64, 1, 0x3000))


def execute(tmp, name, rom):
    rom_file, executable = tmp / f"{name}.hex", tmp / f"{name}.vvp"
    rom_file.write_text(rom_text(rom), encoding="ascii")
    run(["iverilog", "-g2012", "-s", "tb_gpu_system", "-o", str(executable),
         f'-Ptb_gpu_system.ROM_FILE="{rom_file}"', *SOURCES])
    lines = run(["vvp", str(executable)], timeout=120).splitlines()
    cpu = CPU(GraphicsBus(rom))
    cpu.run(3_000_000)
    assert cpu.halted
    def dump(kind):
        return [int(line[2:], 16) for line in lines if line.startswith(kind + " ")]
    def words(data):
        return [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]
    assert dump("V") == words(cpu.bus.gpu.vram), (name, "video memory")
    assert dump("M") == words(cpu.bus.ram), (name, "main RAM")
    clocks = next(line for line in lines if line.startswith("CLOCKS"))
    return *map(int, clocks.split()[1:]), bytes(cpu.bus.gpu.vram)


def measure(pool, tmp):
    jobs = []
    for number, (label, prepare, alone, helped) in enumerate(tasks()):
        for kind, body in (("cpu", alone), ("gpu", helped)):
            rom = assemble(SETUP + prepare + " STA 0x3ff0\n" + body + " STA 0x3ff1\n HLT\n")
            jobs.append((label, pool.submit(execute, tmp, f"{number}-{kind}", rom)))
    results = [(label, job.result()) for label, job in jobs]
    for (label, alone), (_, helped) in zip(results[::2], results[1::2]):
        assert alone[2] == helped[2], (label, "the two programs draw different pictures")
        yield label, alone[0], helped[0], helped[1]


def main():
    with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor(os.cpu_count()) as pool:
        print(f"{'task':34} {'CPU alone':>10} {'CPU busy':>9} {'done in':>8}  clocks")
        for label, alone, busy, done in measure(pool, Path(directory)):
            print(f"{label:34} {alone:10} {busy:9} {done:8}  "
                  f"x{alone / busy:.0f} less CPU, x{alone / done:.1f} faster")


if __name__ == "__main__":
    main()
