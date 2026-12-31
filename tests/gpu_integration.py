"""Nexo2D RTL against its functional model: whole frames pixel by pixel, block
moves word by word, both memory backends, with CPU and DMA traffic. Then the real CPU
runs the demo and the benchmark programs."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import random
import re
import tempfile
from soc_integration import ROOT, run
from emulator.gpu import GPU
from benchmarks.gpu import execute, interference, measure
from emulator.gpu import GraphicsBus
from emulator.nexo8 import CPU
from soc_integration import BACKENDS, SOURCES as SOC
from tools.rom_image import rom_text
from tools.gpu_demo import build

SOURCES = ["rtl/gpu/vram.sv" if "rtl/gpu/vram.sv" in SOC else "rtl/chip/memory.sv", "rtl/gpu/gpu.sv", "rtl/gpu/tb_gpu.sv", "rtl/soc/tb_spram_model.sv"]


def palette(rng):
    out = [(0xFE10, 0)]
    for _ in range(256):
        out += [(0xFE11, rng.randrange(256)), (0xFE12, rng.randrange(256))]
    return out


def random_scene(seed):
    """Random memory and registers. Random patterns make every pixel count."""
    rng = random.Random(seed)
    vram, ram = rng.randbytes(32768), rng.randbytes(8192)
    if seed % 3 == 0:  # mostly colour 0, to see through the layers
        vram = bytes(b & rng.choice((0, 0, 15, 240, 255)) for b in vram)
    script = palette(rng) + [(0xFE00 + r, rng.randrange(256)) for r in range(1, 12)]
    return vram, ram, script + [(0xFE00, rng.randrange(128) | (15 if seed % 4 else 1))]


def crowded_scene(small=False):
    """The most memory a line can need: two scrolled tile layers and 64 sprites."""
    rng = random.Random(99)
    vram = bytearray(rng.randbytes(32768))
    for sprite in range(64):
        vram[0x7F00 + 4*sprite:0x7F02 + 4*sprite] = bytes([100 + sprite // 32, sprite * 4])
    registers = [0, 0x10, 0x82, 0x04, 0x7F, 3, 0, 5, 7, 1, 9]
    script = palette(rng) + [(0xFE01 + r, v) for r, v in enumerate(registers)]
    return bytes(vram), bytes(8192), script + [(0xFE00, 0x0F if small else 0x4F)]


def random_moves(seed):
    rng = random.Random(seed)
    # The painter competes for memory with a busy scene.
    script = palette(rng)[:3] + [(0xFE00 + r, rng.randrange(256)) for r in range(1, 12)]
    script.append((0xFE00, 0x4F))
    for n in range(25):
        width, height = rng.choice([(1, 1), (40, 1), (rng.randrange(1, 40), rng.randrange(1, 9)),
                                    (rng.randrange(1, 5), rng.randrange(1, 60))])
        source = rng.choice([rng.randrange(0x2000, 0x4000), rng.randrange(0x4000, 0xC000),
                             rng.choice([0x3FF0, 0xBFF0, 0x4004])])
        near = source + rng.randrange(-90, 90) if source > 0x4200 else 0x4000 + rng.randrange(32768)
        target = rng.choice([near, 0x4000 + rng.randrange(32768)]) & 0xFFFF
        values = {0x14: source, 0x15: source >> 8, 0x16: target, 0x17: target >> 8,
                  0x18: width, 0x19: height, 0x1A: rng.choice([0, 24, 255, rng.randrange(256)]),
                  0x1B: rng.choice([0, 24, 255, rng.randrange(256)]),
                  0x1C: rng.randrange(256) & rng.choice([15, 240, 255]), 0x1D: rng.randrange(256)}
        order = list(values)
        rng.shuffle(order)
        # Sometimes continue from where the previous move ended.
        skip = {0x14, 0x15, 0x16, 0x17} if n and rng.random() < .2 else set()
        script += [(0xFE00 + r, values[r] & 255) for r in order if r not in skip]
        script.append((0xFE1E, rng.randrange(8)))
    vram = bytes(b & rng.choice((15, 240, 255)) for b in rng.randbytes(32768))
    return vram, rng.randbytes(8192), script


def words(data):
    return "\n".join(f"{data[i] | data[i+1] << 8:04x}" for i in range(0, len(data), 2))


def check(executable, directory, name, scene, frame, noise):
    vram, ram, script = scene
    model = GPU(bytearray(ram))
    model.vram[:] = vram
    for address, value in script:
        model.write(address, value)
    directory.mkdir()
    (directory / "vram.hex").write_text(words(vram))
    (directory / "ram.hex").write_text(words(ram))
    (directory / "script.hex").write_text("\n".join(f"{a:04x}{v:02x}" for a, v in script))
    log = run(["vvp", str(executable), f"+DIR={directory}", f"+FRAME={int(frame)}",
               f"+NOISE={noise}"], timeout=300)
    cost, wait, errors = map(int, re.search(r"STATS (\d+) (\d+) (\d+)", log).groups())
    assert errors == 0 and cost < 800 and wait <= 8, (name, errors, cost, wait)
    actual = (directory / "vram.out").read_text().split()
    expected = words(model.vram).split()
    wrong = [i for i in range(16384) if actual[i] != expected[i]]
    assert not wrong, (name, "video memory", hex(0x4000 + 2*wrong[0]),
                       actual[wrong[0]], expected[wrong[0]], len(wrong))
    if frame:
        lines = (directory / "frame.txt").read_text().split()
        assert len(lines) == 240, (name, len(lines), lines[:1])
        for y, (line, wanted) in enumerate(zip(lines, model.render())):
            got = [int(line[3*x:3*x+3], 16) for x in range(320)]
            bad = [x for x in range(320) if got[x] != wanted[x]]
            assert not bad, (name, f"line {y}", bad[:8], hex(got[bad[0]]), hex(wanted[bad[0]]))
    return f"PASS {name:22} painter={cost:3}/800 clocks, longest CPU wait={wait:2}"


def control(tmp):
    executable = tmp / "control"
    run(["iverilog", "-g2012", "-s", "tb_gpu_control", "-o", str(executable), "rtl/gpu/vram.sv",
         "rtl/gpu/gpu.sv", "rtl/gpu/tb_gpu_control.sv"])
    output = run(["vvp", str(executable)], timeout=60)
    assert "PASS" in output, output
    print(output.splitlines()[0], flush=True)


def board(tmp):
    """The demo, as a monitor sees it at the pins of the FPGA with the CPU halted."""
    rom, executable = tmp / "board.hex", tmp / "board"
    rom.write_text(rom_text(build()), encoding="ascii")
    run(["iverilog", "-g2012", "-s", "tb_gpu_board", "-o", str(executable),
         f'-Ptb_gpu_board.ROM_FILE="{rom}"', *SOC, "hardware/icebreaker/top.sv",
         "rtl/gpu/tb_gpu_board.sv"])
    lines = run(["vvp", str(executable)], timeout=120).splitlines()
    pixels = [int(line[2:], 16) for line in lines if line.startswith("D ")]
    cpu = CPU(GraphicsBus(build()))
    cpu.run()
    expected = [pixel for line in cpu.bus.gpu.render() for _ in (0, 1)
                for pixel in line for _ in (0, 1)]
    assert pixels == expected, "the picture at the video pins"
    print("PASS video pins: 640x480 picture and timing of the demo", flush=True)


def main(scenes=9, moves=40):
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        programs = []
        for spram in BACKENDS:
            programs.append(tmp / f"gpu{spram}.vvp")
            run(["iverilog", "-g2012", "-s", "tb_gpu", f"-Ptb_gpu.USE_SPRAM={spram}",
                 "-o", str(programs[-1]), *SOURCES])
        jobs = [("crowded", crowded_scene(), True, 7), ("crowded-quiet", crowded_scene(), True, 0),
                ("crowded-small", crowded_scene(True), True, 5)]
        jobs += [(f"scene-{s}", random_scene(s), True, s * (s % 4 != 3)) for s in range(1, scenes + 1)]
        jobs += [(f"moves-{s}", random_moves(s), False, s) for s in range(1, moves + 1)]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            running = [pool.submit(check, programs[n % len(programs)], tmp / job[0], *job)
                       for n, job in enumerate(jobs)]
            for job in running:
                print(job.result(), flush=True)
    with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor(os.cpu_count()) as pool:
        control(Path(directory))
        pins = pool.submit(board, Path(directory))
        execute(Path(directory), "demo", build())
        for label, alone, busy, done in measure(pool, Path(directory)):
            assert busy * 50 < alone and done * 5 < alone, label
            print(f"PASS {label}: {alone} clocks on the CPU, {busy} to order it, {done} to finish")
        for label, quiet, shared in interference(pool, Path(directory)):
            assert shared < quiet * 1.7, label
            print(f"PASS {label}: {quiet} clocks alone, {shared} during a DMA copy")
        pins.result()
    print(f"PASS: {scenes + 3} frames of 76800 pixels and {moves * 25} block moves equal to the model")


if __name__ == "__main__":
    main()
