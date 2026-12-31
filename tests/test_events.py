"""Functional ISA v0.2 tests; actual event timing is tested independently in RTL."""
from pathlib import Path
import unittest
from emulator.nexo8 import CPU, Fault
from emulator.nexo8_os import MonitorBus, drive
from tools.assemble import assemble

ROOT=Path(__file__).resolve().parents[1]
# Four filler vectors keep IRQ entry fixed at 000f. Precise CALL return address.
CPU_PROGRAM="""
JMP start
JMP start
JMP start
JMP start
JMP start
JMP handler
start: DI
LDI 0x55
CMP 0x55
LDX 0x22
WFE
STA 0x2000
EI
CALL sub
DI
WFE
HLT
sub: ADD 1
RET
handler: LDI 0xa5
STA 0x2001
LDX 0x77
CMP 0xff
EI
IRET
"""

class EventTests(unittest.TestCase):
    def test_wait_quiet_and_pending_wake(self):
        bus=MonitorBus(assemble("WFE\nHLT")); bus.write(0xff06,1)
        cpu=CPU(bus); cpu.step(); self.assertTrue(cpu.sleeping)
        counters=(bus.reads,bus.writes,cpu.retired,cpu.pc)
        for _ in range(100): cpu.step()
        self.assertEqual((bus.reads,bus.writes,cpu.retired,cpu.pc),counters)
        bus.incoming.append(0x41); cpu.step()
        self.assertTrue(cpu.halted); self.assertFalse(cpu.irq_active)
        # Pending before WFE must also wake, including with IE=0.
        cpu=CPU(bus); cpu.step(); cpu.step(); self.assertTrue(cpu.halted)
    def test_context_and_precise_call(self):
        bus=MonitorBus(assemble(CPU_PROGRAM)); bus.write(0xff06,1)
        cpu=CPU(bus)
        while not cpu.sleeping: cpu.step()
        bus.incoming.append(0x41); cpu.step(); bus.incoming.clear()
        self.assertEqual(bus.ram[0],0x55)
        cpu.step(); self.assertTrue(cpu.irq_enabled)
        bus.incoming.append(0x42); cpu.step()
        resume=cpu.pc
        self.assertEqual(cpu.sp,0x3ffe); self.assertTrue(cpu.irq_scheduled)
        cpu.step(); self.assertTrue(cpu.irq_active)
        while cpu.irq_active and bus.ram[1]!=0xa5: cpu.step()
        for _ in range(3): cpu.step() # LDX, CMP, EI during active handler
        self.assertFalse(cpu.irq_enabled); self.assertTrue(cpu.irq_active)
        bus.incoming.clear(); cpu.step() # IRET
        self.assertEqual((cpu.pc,cpu.sp,cpu.a,cpu.x,cpu.z,cpu.c),(resume,0x3ffe,0x55,0x22,False,True))
        self.assertTrue(cpu.irq_enabled); self.assertFalse(cpu.irq_active)
        while not cpu.sleeping: cpu.step()
        bus.incoming.append(0x43); cpu.step()
        self.assertEqual((cpu.halted,cpu.a,cpu.sp),(True,0x56,0x4000))
    def test_timer_and_rx_mask(self):
        bus=MonitorBus(b""); self.assertFalse(bus.event_pending)
        bus.update_ticks(1); self.assertEqual(bus.read(0xff07),2)
        bus.write(0xff06,1); self.assertFalse(bus.event_pending)
        bus.incoming.append(7); self.assertTrue(bus.event_pending)
        bus.write(0xff07,3); self.assertEqual(bus.read(0xff07),1)
        self.assertEqual(bus.read(0xff02),7); self.assertFalse(bus.event_pending)
        bus.errors=4; self.assertTrue(bus.event_pending)
        bus.write(0xff03,1); self.assertFalse(bus.event_pending)
        bus.write(0xff06,0xff); self.assertEqual(bus.read(0xff06),3)
        bus.update_ticks(2); self.assertTrue(bus.event_pending)
    def test_iret_without_irq_fault(self):
        cpu=CPU(MonitorBus(assemble("IRET")))
        with self.assertRaises(Fault): cpu.step()
        self.assertEqual(cpu.retired,0)
    def test_monitor_sleeps_and_resumes(self):
        cpu=CPU(MonitorBus(assemble((ROOT/"os/nexoos.asm").read_text())))
        drive(cpu,prompt=True)
        for _ in range(100): cpu.step()
        self.assertTrue(cpu.sleeping); self.assertFalse(cpu.irq_enabled)
        count=cpu.bus.reads; steps=cpu.retired
        for _ in range(100): cpu.step()
        self.assertEqual((cpu.bus.reads,cpu.retired),(count,steps))
        cpu.bus.incoming.extend(b"help\rhalt\r"); drive(cpu)
        self.assertTrue(cpu.halted); self.assertIn(b"help info mem time cls halt jobs [0-3]",cpu.bus.output)

if __name__=="__main__": unittest.main()
