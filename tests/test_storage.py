"""M3.3: execute the real ROM, including reboot and cuts at every byte."""
from pathlib import Path
import unittest
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive, FRAM_SIZE
from tools.assemble import assemble

ROM = assemble((Path(__file__).resolve().parents[1]/"os/nexoos.asm").read_text())

def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
    return crc

def record(gen, payload):
    fields = bytes([gen, len(payload)]) + payload
    return b"\xa5" + fields + bytes([crc8(fields)])

def session(script, fram=None, bus_cls=MonitorBus):
    cpu = CPU(bus_cls(ROM, script, fram))
    peak = drive(cpu)
    assert cpu.halted and cpu.sp == 0x4000 and peak <= 256
    return cpu, bytes(cpu.bus.output), peak

class PowerCut(Exception):
    pass

class CutBus(MonitorBus):
    remaining = 0
    def write(self, address, value):
        if address == 0xff0a:
            if self.remaining == 0:
                raise PowerCut
            self.remaining -= 1
        super().write(address, value)

class MissingBus(MonitorBus):
    def write(self, address, value):
        if address == 0xff0a:  # no attached device: MISO pulled high
            self.fram_address = (self.fram_address + 1) & 0x7fff
            self.writes += 1
        else:
            super().write(address, value)

class StorageTests(unittest.TestCase):
    def test_persistent_two_files_and_delete(self):
        text = b"abcdefghijklmnopqrstuvwx"
        cpu, out, peak = session(b"ls\rsave 0 "+text+b"\rsave 1 cfg\rls\rhalt\r")
        self.assertIn(b"0:18 1:03", out)
        self.assertEqual(cpu.bus.fram[:28], record(0,text))
        self.assertEqual(cpu.bus.fram[64:71], record(0,b"cfg"))
        self.assertLessEqual(peak, 32)
        cpu,out,_ = session(b"cat 0\rcat 1\rdel 0\rhalt\r", cpu.bus.fram)
        self.assertIn(b"cat 0\r\n"+text+b"\r\n",out)
        self.assertIn(b"cat 1\r\ncfg\r\n",out)
        _,out,_ = session(b"cat 0\rcat 1\rls\rhalt\r",cpu.bus.fram)
        self.assertIn(b"cat 0\r\nERR empty",out)
        self.assertIn(b"cat 1\r\ncfg",out)
        self.assertIn(b"0:00 1:03",out)

    def test_every_interrupted_write(self):
        cpu,_,_=session(b"save 0 old\rsave 1 keep\rhalt\r")
        original=bytes(cpu.bus.fram)
        payload=b"abcdefghijklmnopqrstuvwx"
        # invalidation + gen + len + payload + CRC + commit = 29 writes.
        for command, new, count in [(b"save 0 "+payload, payload, 29),(b"del 0",b"ERR empty",5)]:
            for cut in range(count+1):
                with self.subTest(command=command,cut=cut):
                    CutBus.remaining = cut
                    fram=bytearray(original)
                    try:
                        session(command+b"\rhalt\r",fram,CutBus)
                    except PowerCut:
                        self.assertLess(cut,count)
                    _,out,_=session(b"cat 0\rcat 1\rhalt\r",fram)
                    want=b"old" if cut<count else new
                    self.assertIn(b"cat 0\r\n"+want+b"\r\n",out)
                    self.assertIn(b"cat 1\r\nkeep\r\n",out)

    def test_crc_fallback_and_generation_wrap(self):
        fram=bytearray(b"\xff"*FRAM_SIZE)
        r=record(254,b"older"); fram[:len(r)]=r
        r=record(255,b"latest"); fram[32:32+len(r)]=r
        cpu,out,_=session(b"cat 0\rsave 0 wrap\rcat 0\rhalt\r",fram)
        self.assertIn(b"cat 0\r\nlatest",out)
        self.assertIn(b"cat 0\r\nwrap",out)
        self.assertEqual(fram[:8],record(0,b"wrap"))
        fram[4]^=1
        _,out,_=session(b"cat 0\rhalt\r",fram)
        self.assertIn(b"cat 0\r\nlatest",out)

    def test_missing_and_bounds(self):
        _,out,_=session(b"save 0 no device\rcat 0\rhalt\r",bus_cls=MissingBus)
        self.assertIn(b"ERR storage",out)
        self.assertNotIn(b"\r\nOK\r\n",out)
        _,out,_=session(b"save 2 nope\rsave 0 \rcat 2\rdel 9\r"+b"save 0 "+b"x"*25+b"\rhalt\r")
        self.assertEqual(out.count(b"ERR command"),4)
        self.assertIn(b"ERR line too long",out)

    def test_fram_mmio_autoincrement_and_wrap(self):
        bus=MonitorBus(ROM)
        bus.write(0xff08,255); bus.write(0xff09,255)
        bus.write(0xff0a,0x52); bus.write(0xff0a,0x85)
        self.assertEqual((bus.fram[-1],bus.fram[0]),(0x52,0x85))
        self.assertEqual((bus.read(0xff09),bus.read(0xff08)),(0,1))
        bus.write(0xff08,255); bus.write(0xff09,127)
        self.assertEqual([bus.read(0xff0a),bus.read(0xff0a)],[0x52,0x85])

class SchedulerTests(unittest.TestCase):
    def settle(self,cpu):
        for _ in range(2000):
            cpu.step()
            if cpu.sleeping and not cpu.bus.event_pending:
                return
        self.fail("did not return to sleep")
    def test_timer_wake_bounded_fair_and_disabled(self):
        bus=MonitorBus(ROM,b"jobs 3\r")
        cpu=CPU(bus)
        drive(cpu,prompt=True); drive(cpu,prompt=True)
        self.settle(cpu)
        self.assertEqual(bus.event_mask,3)
        for tick in range(1,11):
            a,b=bus.ram[0x25:0x27]
            before=cpu.retired
            bus.update_ticks(bus.ticks+1)
            self.settle(cpu)
            self.assertEqual(tuple(bus.ram[0x25:0x27]),((a+1)&255,(b+1)&255))
            self.assertLess(cpu.retired-before,50)
            self.assertFalse(cpu.irq_enabled)
        bus.incoming.extend(b"jobs 1\r")
        drive(cpu,prompt=True); self.settle(cpu)
        a,b=bus.ram[0x25:0x27]
        bus.update_ticks(bus.ticks+1); self.settle(cpu)
        self.assertEqual(tuple(bus.ram[0x25:0x27]),((a+1)&255,b))
        bus.incoming.extend(b"jobs 0\r")
        drive(cpu,prompt=True); self.settle(cpu)
        r=cpu.retired; bus.update_ticks(bus.ticks+1)
        for _ in range(100): cpu.step()
        self.assertEqual(cpu.retired,r)
        self.assertEqual(bus.event_mask,1)

if __name__=="__main__":
    unittest.main()
