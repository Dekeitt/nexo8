"""Directed precise IRQ, real timer event loop and memory-mapped event semantics."""
from pathlib import Path
import tempfile
from soc_integration import ROOT,SOURCES,run
from test_events import CPU_PROGRAM
from tools.assemble import assemble
from tools.rom_image import rom_text


def main():
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); rom=d/"irq.hex"; exe=d/"event.vvp"
        rom.write_text(rom_text(assemble(CPU_PROGRAM)),encoding="ascii")
        run(["iverilog","-g2012","-s","tb_cpu_events","-o",str(exe),
             f'-Ptb_cpu_events.ROM_FILE="{rom}"',"rtl/alu.sv","rtl/cpu.sv","rtl/tb_cpu_events.sv"])
        print(run(["vvp",str(exe)]).strip())
        rom.write_text(rom_text(assemble((ROOT/"firmware/irq_timer.asm").read_text())),encoding="ascii")
        for spram in (0,1):
            run(["iverilog","-g2012","-s","tb_irq_timer","-o",str(exe),f'-Ptb_irq_timer.ROM_FILE="{rom}"',
                 f"-Ptb_irq_timer.USE_SPRAM={spram}",*SOURCES,"rtl/soc/tb_irq_timer.sv"])
            print(run(["vvp",str(exe)]).strip())

if __name__=="__main__": main()
