"""Simulate the M2 SoC, both memory backends, and the actual UART pin."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assemble import assemble
from tools.rom_image import rom_text

SOURCES = ["rtl/alu.sv", "rtl/cpu.sv", "rtl/soc/uart_tx.sv", "rtl/soc/uart_rx.sv", "rtl/soc/timer.sv", "rtl/soc/memory.sv",
           "rtl/soc/bus.sv", "rtl/gpu/vram.sv", "rtl/gpu/gpu.sv", "rtl/soc/soc.sv", "rtl/soc/tb_spram_model.sv", "rtl/soc/tb_fram_model.sv"]
BACKENDS = (0, 1)    # portable memory, iCE40 SPRAM
if os.environ.get("NEXO8_CHIP"):
    # The memories of the chip, whose model takes the place of the portable one.
    SOURCES = [s for s in SOURCES if s != "rtl/gpu/vram.sv"]
    SOURCES[SOURCES.index("rtl/soc/memory.sv")] = "rtl/chip/memory.sv"
    BACKENDS = (0,)
BOOT = assemble((ROOT/"firmware/hello.asm").read_text())
SELFTEST = assemble((ROOT/"firmware/soc_selftest.asm").read_text())


def run(cmd, timeout=60):
    p = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=timeout)
    if p.returncode:
        raise AssertionError(f"{' '.join(map(str,cmd))}\n{p.stdout[-5000:]}\n{p.stderr[-5000:]}")
    return p.stdout


def compile_tb(tb, executable, rom=None, spram=None):
    cmd = ["iverilog", "-g2012", "-s", tb, "-o", str(executable)]
    if rom is not None:
        cmd.append(f'-P{tb}.ROM_FILE="{rom}"')
    if spram is not None:
        cmd.append(f"-P{tb}.USE_SPRAM={spram}")
    cmd.extend(SOURCES + (["hardware/icebreaker/top.sv"] if tb == "tb_board" else []) + [f"rtl/soc/{tb}.sv"])
    run(cmd)


def main():
    if not shutil.which("iverilog") or not shutil.which("vvp"):
        raise SystemExit("Install Icarus Verilog to run SoC tests")
    cases = [
        ("boot", BOOT, b"NEXO8 BOOT\n", 0),
        ("selftest", SELFTEST, b"OK\n", 0),
        ("ram-execution", assemble("LDI 1\nSTA 0x2000\nJMP 0x2000"), b"", 0),
        ("rom-write", assemble("STA 0"), b"", 1),
        ("unmapped", assemble("LDA 0xc000"), b"", 1),
        ("uart-read-tx", assemble("LDA 0xff00"), b"", 1),
        ("uart-write-status", assemble("STA 0xff01"), b"", 1),
        ("illegal", b"\xff", b"", 2),
        ("stack-underflow", assemble("POP"), b"", 4),
    ]
    with tempfile.TemporaryDirectory() as d:
        d=Path(d)
        rom=d/"image.hex"
        exe=d/"test.vvp"
        compile_tb("tb_uart",exe)
        print(run(["vvp",str(exe)]).strip())
        for blocks in ([], ["-DCHIP_BLOCKS"]):    # as a model, and down to the SRAM blocks
            run(["iverilog", "-g2012", *blocks, "-s", "tb_memory", "-o", str(exe), "rtl/chip/memory.sv",
                 "rtl/chip/tb_blocks.sv", "rtl/chip/tb_memory.sv"])
            print(run(["vvp",str(exe)]).splitlines()[0])
        for spram in BACKENDS:
            rom.write_text(rom_text(BOOT),encoding="ascii")
            compile_tb("tb_bus",exe,rom,spram)
            print(run(["vvp",str(exe)]).strip())
            compile_tb("tb_fram",exe,rom,spram)
            print(run(["vvp",str(exe)]).strip())
            compile_tb("tb_soc",exe,rom,spram)
            for name,image,expected,expected_fault in cases:
                rom.write_text(rom_text(image),encoding="ascii")
                lines=run(["vvp",str(exe)]).splitlines()
                tx=bytes(int(line.split()[1],16) for line in lines if line.startswith("TX "))
                rx=bytes(int(line.split()[1],16) for line in lines if line.startswith("RX "))
                done=[line for line in lines if line.startswith("DONE ")]
                assert len(done)==1, (name,lines)
                halted,fault,scrub,cycles,retired,stalls,received=map(int,done[0].split()[1:])
                assert tx == rx == expected, (spram,name,tx,rx,expected)
                assert fault == expected_fault and halted == (fault == 0)
                assert scrub == 4096 and received == len(expected)
                if name=="boot":
                    assert retired==59 and stalls>0
                print(f"PASS {name:16} SPRAM={spram} reset={scrub} cycles={cycles} "
                      f"retired={retired} stalls={stalls} UART={rx!r} fault={fault}")
        rom.write_text(rom_text(BOOT),encoding="ascii")
        compile_tb("tb_board",exe,rom)
        print(run(["vvp",str(exe)]).strip())
        print(f"PASS: {len(cases)*len(BACKENDS)} integrated SoC simulations, {len(BACKENDS)} RAM tests, UART sweep and board reset")


if __name__=="__main__":
    main()
