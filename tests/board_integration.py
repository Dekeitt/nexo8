"""The test ROM in the whole FPGA design, seen only from its pins: orders on the serial line,
a FRAM on its connector, both lights, and the picture against the model."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from soc_integration import SOURCES, run
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive
from tools.board_test import PROMPT, build
from tools.rom_image import rom_text

SHORT = dict(ram_end=0x22, video_end=0x42)    # The emulator tests all of the memory.


def orders(text, echo=range(0, 256, 5)):
    """Each letter waits for a prompt; the bytes of the echo go one after another."""
    out = []
    for letter in text:
        out.append(0x100 | ord(letter))
        if letter == "e": out += [*echo] + [0x55] * (256 - len(echo))
    return out


def simulate(folder, executable, text):
    folder.mkdir()
    (folder / "script.hex").write_text("\n".join(f"{word:03x}" for word in orders(text)))
    lines = run(["vvp", str(executable), f"+DIR={folder}"], timeout=300).splitlines()
    said = bytes(int(line.split()[1], 16) for line in lines if line.startswith("T "))
    return said, [int(line[2:], 16) for line in lines if line.startswith("D ")], [line for line in lines if line[:3] in ("RED", "FRA")]


def model(text):
    cpu = CPU(MonitorBus(build(**SHORT)))
    for word in orders(text):
        if word & 0x100:
            while not cpu.bus.output.endswith(PROMPT) or not cpu.sleeping: cpu.step()
        cpu.bus.incoming.append(word & 255)
    drive(cpu)
    return bytes(cpu.bus.output), [pixel for line in cpu.bus.gpu.render() for _ in (0, 1) for pixel in line for _ in (0, 1)]


def main():
    with tempfile.TemporaryDirectory() as directory, ThreadPoolExecutor(3) as pool:
        tmp = Path(directory); rom, executable = tmp / "rom.hex", tmp / "board.vvp"
        rom.write_text(rom_text(build(**SHORT)), encoding="ascii")
        run(["iverilog", "-g2012", "-s", "tb_board_test", f'-Ptb_board_test.ROM_FILE="{rom}"', "-o", str(executable),
             *SOURCES, "hardware/icebreaker/top.sv", "rtl/soc/tb_board_test.sv"])
        memories, serial, trap = (pool.submit(simulate, tmp / name, executable, name) for name in ("mvfg", "eg", "x"))
        for job, text, used in ((memories, "mvfg", "FRAM 64 48"), (serial, "eg", "FRAM 0 0")):
            said, picture, state = job.result(); expected, card = model(text)
            assert said == expected, (text, said, expected)
            assert picture == card, (text, "the picture at the pins")
            assert state == [used], (state, "reads and writes that the FRAM understood")
            print(f"PASS board test {text}: answers, green light, FRAM kept and 640x480 picture equal to the model", flush=True)
        assert trap.result()[2] == ["RED"]
        print("PASS board test x: red light")


if __name__ == "__main__":
    main()
