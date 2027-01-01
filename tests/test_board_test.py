"""The board test against a healthy machine and against broken ones, in the emulator."""
from pathlib import Path
import contextlib, io, sys, unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from emulator.nexo8 import CPU, Fault
from emulator.nexo8_os import MonitorBus
from tools.board_test import BANNER, PROMPT, Board, build, report, session

ROM = build()


class Broken(MonitorBus):
    """`fault(address, value)` changes what a read returns; `alias` changes where it goes."""
    fault = staticmethod(lambda address, value: value)
    alias = staticmethod(lambda address: address)
    def read(self, address): return self.fault(address, super().read(self.alias(address)))
    def write(self, address, value): super().write(self.alias(address), value)


class Machine:
    """A serial port with the emulated board behind. Its clock is the count of reads."""
    def __init__(self, bus=MonitorBus, fram=None, **faults):
        self.kind, self.faults, self.fram = bus, faults, fram if fram is not None else bytearray(range(256)) * 128
        self.time = 0.0; self.lamp = "none"; self.reset()
    def reset(self):
        bus = self.kind(ROM, fram=self.fram); self.lamp = "none"
        for name, action in self.faults.items(): setattr(bus, name, action)
        self.cpu, self.sent = CPU(bus), 0
    def write(self, data): self.cpu.bus.incoming.extend(data)
    def read(self, count):
        for _ in range(3_000_000):
            if len(self.cpu.bus.output) > self.sent:
                self.sent += 1
                return bytes(self.cpu.bus.output[self.sent - 1:self.sent])
            if self.lamp != "none": break
            if self.cpu.sleeping and not self.cpu.bus.event_pending: break
            try: self.cpu.step()
            except Fault: self.lamp = "red"
            if self.cpu.halted: self.lamp = "green"
        self.time += 1.0
        return b""


def talk(machine):
    board = Board(machine, now=lambda: machine.time)
    board.until(BANNER, 5); board.until(PROMPT, 5)
    return board


class BoardTest(unittest.TestCase):
    def test_a_good_board_passes_and_keeps_its_files(self):
        machine = Machine(); before = bytes(machine.fram); board = talk(machine)
        for letter in "mvf": self.assertEqual(board.memory(letter), (True, "correcta"), letter)
        self.assertTrue(board.echo()[0]); self.assertEqual(bytes(machine.fram), before)

    def test_each_broken_wire_is_found(self):
        in_ram, in_video = lambda a: 0x2000 <= a < 0x3F00, lambda a: 0x4000 <= a < 0xC000
        for bit in range(8):
            for letter, inside in (("m", in_ram), ("v", in_video)):
                board = talk(Machine(Broken, fault=lambda a, v, i=inside, b=bit: v & ~(1 << b) & 255 if i(a) else v))
                good, detail = board.memory(letter)
                self.assertFalse(good); self.assertTrue(detail.endswith(f"{1 << bit:08b}"), detail)
        for letter, inside, wires in (("m", in_ram, range(12)), ("v", in_video, range(14))):
            for wire in wires:  # This address wire is cut: two halves of the memory are one.
                cut = lambda a, i=inside, w=wire: a & ~(1 << w) if i(a) and i(a & ~(1 << w)) else a
                with self.subTest(letter=letter, wire=wire): self.assertFalse(talk(Machine(Broken, alias=cut)).memory(letter)[0])

    def test_a_single_bad_byte_is_found(self):
        for letter, place in (("m", 0x2000), ("m", 0x3EFF), ("v", 0x4000), ("v", 0xBFFF)):
            for good_value in (0, 255):  # Stuck at either value.
                board = talk(Machine(Broken, fault=lambda a, v: good_value if a == place else v))
                self.assertEqual(board.memory(letter)[1].split()[1].rstrip(","), f"{place:04X}")

    def test_the_fram_and_its_wires(self):
        self.assertFalse(talk(Machine(Broken, fault=lambda a, v: 255 if a == 0xFF0A else v)).memory("f")[0])  # Absent.
        for wire in range(15):
            class Cut(bytearray):
                def __getitem__(self, i): return bytearray.__getitem__(self, i & ~(1 << wire))
                def __setitem__(self, i, v): bytearray.__setitem__(self, i & ~(1 << wire), v)
            with self.subTest(wire=wire): self.assertFalse(talk(Machine(fram=Cut(bytes(32768)))).memory("f")[0])

    def test_a_serial_line_that_changes_or_loses_bytes(self):
        seen = [0]
        def damage(address, value):
            seen[0] += address == 0xFF02
            return value ^ 1 if address == 0xFF02 and seen[0] == 100 else value
        self.assertEqual(talk(Machine(Broken, fault=damage)).echo(), (False, "1 de 256 bytes mal"))
        machine = Machine(); board = talk(machine); write = machine.write
        machine.write = lambda data: write(data[:-3])
        self.assertEqual(board.echo(), (False, "3 de 256 bytes mal"))

    def test_the_whole_session(self):
        machine = Machine(); lamps = []
        def person(text):
            if "ulsa el botón" in text: machine.reset(); return ""
            if "luz" in text: machine.read(1); lamps.append(machine.lamp)
            return "120 mA" if "Consumo" in text else "s"
        board = Board(machine, now=lambda: machine.time); board.clock = lambda seconds: (True, "+0.00 %")
        
        with contextlib.redirect_stdout(io.StringIO()): rows = session(board, person, power=True)
        self.assertEqual([name for name, good, _ in rows if not good], []); self.assertEqual(lamps, ["green", "red"]); self.assertEqual(len(rows), 18)
        self.assertIn("18 de 18 bien", report(rows, "puerto"))

    def test_the_clock(self):
        for ticks, good in (((0xF000, 0x3E20), True), ((0x0000, 0x4E52), True), ((0x0000, 0x4F80), False)):  # 20.000, 20.050 and 20.352 s
            now = [0.0]; board = Board(None, now=lambda: now[0]); answers = iter(f"{t:04X}" for t in ticks); board.ask = lambda letter: next(answers)
            with mock.patch("time.sleep", lambda s: now.__setitem__(0, now[0] + s)): self.assertEqual(board.clock(20)[0], good, ticks)

    def test_a_dead_board_ends_the_session(self):
        machine = Machine(); machine.read = lambda count: setattr(machine, "time", machine.time + 1) or b""
        
        with contextlib.redirect_stdout(io.StringIO()): rows = session(Board(machine, now=lambda: machine.time), lambda text: "")
        self.assertEqual([good for _, good, _ in rows], [False])


if __name__ == "__main__":
    unittest.main()
