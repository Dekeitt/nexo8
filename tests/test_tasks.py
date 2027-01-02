"""Tasks of NexoOS 0.7: turns, stacks, time, memory, and programs moved from their address."""
from pathlib import Path
import unittest

from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, PROMPT
from tools.upload_app import load_command as checked_load
from tests.test_storage import ROM, disk, files, load_command, session
from tools.assemble import assemble, assemble_with_labels
from tools.play import assemble_app
from tools.task import build

ROOT = Path(__file__).resolve().parents[1]
CLOCK = (ROOT / "os/apps/clock.asm").read_text()
YIELD, SLEEP, PUTC = "CALL 0x0012", "CALL 0x0018", "CALL 0x0003"


def printer(letter, times, pause=YIELD):
    """Print a letter some times, letting the others go on after each one."""
    return f" LDX {times}\nagain: LDI {ord(letter)}\n {PUTC}\n {pause}\n TXA\n SUB 1\n TAX\n JNZ again\n RET\n"


class Machine:
    """A monitor whose disk holds these programs, with time in milliseconds."""
    def __init__(self, sources=(), other=()):
        contents = {name: ("P", build(source)) for name, source in dict(sources).items()}
        self.cpu = CPU(MonitorBus(ROM, fram=disk(contents | dict(other))))
        self.bus, self.time = self.cpu.bus, 0
        self.settle()

    def settle(self):
        """Run until every task waits. Time does not pass."""
        for _ in range(2_000_000):
            if self.cpu.halted or self.cpu.sleeping and not self.bus.event_pending:
                return
            self.cpu.step()
        raise AssertionError("some task never waits")

    def type(self, text):
        """The answer to a command."""
        start = len(self.bus.output)
        self.bus.incoming.extend(text + b"\r")
        self.settle()
        return bytes(self.bus.output[start:]).removeprefix(text + b"\r\n").removesuffix(PROMPT).decode()

    def tick(self, count=1):
        for _ in range(count):
            self.time += 1
            self.bus.update_ticks(self.time)
            self.settle()

    def listed(self):
        *tasks, free = self.type(b"ps").splitlines()
        return [line.split() for line in tasks], int(free.removeprefix("FREE "), 16)


class TaskTests(unittest.TestCase):
    def test_moved_programs(self):
        source = CLOCK + " LDAX away + 3\n CALL away\n JMP task_main\n" + " NOP\n" * 700 + "away: RET\n .word away\n"
        image = build(source)
        size = image[5] | image[6] << 8
        for page in range(0x21, 0x3E):
            moved = bytearray(image[:size])
            for n in range(size, len(image), 2):
                moved[image[n] | image[n + 1] << 8] += page - 0x21
            whole = ('task_base: JMP task_main\n .ascii "N8"\n .word task_length - task_base\n .compact\n'
                     f"task_main:\n{source}\ntask_length:\n")
            self.assertEqual(moved, assemble(whole, origin=page * 256, max_size=7680), hex(page))
        # The monitor puts them in the same way, one below another.
        _, labels = assemble_with_labels(whole, origin=0x2100, max_size=7680)
        variables = set(range(labels["last"] - 0x2100, labels["char"] - 0x2100 + 1))
        m = Machine({"t": source})
        for number, page in ((1, 0x3B), (2, 0x37), (3, 0x33)):
            self.assertEqual(m.type(b"bg t"), "OK\r\n")
            self.assertEqual(m.listed()[0][-1], [str(number), f"{page:02X}00", "t"])
            at = m.bus.ram[(page - 0x20) * 256:][:size]
            want = assemble(whole, origin=page * 256, max_size=7680)
            self.assertLessEqual({n for n in range(size) if at[n] != want[n]}, variables)

    def test_turns(self):
        # They all rest first, wake in the same millisecond and then take turns.
        m = Machine({n: f" LDI 20\n {SLEEP}\n" + printer(n, k) for n, k in (("a", 4), ("b", 6), ("c", 2))})
        for n in "abc":
            self.assertEqual(m.type(b"bg " + n.encode()), "OK\r\n")
        start = len(m.bus.output)
        m.tick(19)
        self.assertEqual(len(m.bus.output), start)
        m.tick()
        self.assertEqual(m.bus.output[start:], b"abcabcababbb")
        self.assertEqual(m.listed(), ([], 7680))

    def test_fair_and_each_with_its_stack(self):
        # Goes 6 calls down with a value of its own, resting at each level, and checks them back.
        def deep(letter):
            return (f" LDX {ord(letter)}\n LDI 0\n CALL down\n LDI {ord(letter) - 32}\n {PUTC}\n RET\n"
                    f"down: CMP 6\n JZ end\n PUSH\n {YIELD}\n POP\n PUSH\n ADD 1\n CALL down\n {YIELD}\n POP\n STA was\n"
                    f" TXA\n CMP {ord(letter)}\n JNZ bad\n LDA want\n SUB 1\n STA want\n CMPM was\n JNZ bad\nend: RET\n"
                    f"bad: LDI 33\n {PUTC}\n RET\nwas: .byte 0\nwant: .byte 6\n")
        spin = f"loop: LDA count\n ADD 1\n STA count\n {YIELD}\n JMP loop\ncount: .byte 0\n"
        m = Machine({n: deep(n) for n in "xyz"} | {"spin": spin})
        # A task that never rests: the console still answers, so do not wait for silence.
        def run(text, until):
            m.bus.incoming.extend(text)
            start = len(m.bus.output)
            for _ in range(200_000):
                m.cpu.step()
                if m.bus.output[start:].endswith(until):
                    return bytes(m.bus.output[start:])
            self.fail(bytes(m.bus.output[start:]))
        run(b"bg spin\r", PROMPT)
        run(b"bg spin\r", PROMPT)
        out = run(b"bg x\r", b"X") + run(b"bg y\r", b"Y") + run(b"ps\r", PROMPT)
        self.assertNotIn(b"!", out)
        self.assertIn(b"1 3E00 spin\r\n2 3D00 spin\r\nFREE 1C00", out)
        where = build(spin)[5] - 1  # its last byte
        def counts():
            return [m.bus.ram[page + where] for page in (0x1E00, 0x1D00)]
        before = counts()
        for _ in range(5000):
            m.cpu.step()
        first, second = ((new - old) % 256 for new, old in zip(counts(), before))
        self.assertGreater(first, 20)
        self.assertLessEqual(abs(first - second), 1)

    def test_sleep_lasts_what_it_says(self):
        for pause in (1, 7, 255):
            m = Machine({"t": f"loop: LDI {pause}\n {SLEEP}\n LDI 46\n {PUTC}\n JMP loop\n"})
            m.time = 65536 * 3 - 300  # across the wrap of the counter
            m.tick()
            m.type(b"bg t")
            start, seen = m.time, []
            for _ in range(600):
                before = m.cpu.retired
                size = len(m.bus.output)
                m.tick()
                seen += [m.time] * (len(m.bus.output) - size)
                self.assertLess(m.cpu.retired - before, 250)
            self.assertEqual(seen, list(range(start + pause, m.time + 1, pause)))

    def test_no_tick_is_missed(self):
        # A second tick at every instruction from the first: nobody oversleeps.
        m = Machine({"t": f"loop: LDI 1\n {SLEEP}\n JMP loop\n"})
        m.type(b"bg t")
        for steps in range(250):
            m.tick()
            m.time += 1
            m.bus.update_ticks(m.time)
            for _ in range(steps):
                m.cpu.step()
            m.time += 1
            m.bus.update_ticks(m.time)
            m.settle()
            ram = m.bus.ram[0x1F00:]
            self.assertEqual(ram[1], 2)
            self.assertEqual((ram[5] | ram[9] << 8) - m.time, 1, steps)

    def test_nothing_runs_while_all_wait(self):
        m = Machine({"t": f"loop: LDI 200\n {SLEEP}\n JMP loop\n"})
        self.assertEqual(m.bus.event_mask, 1)
        m.type(b"bg t")
        self.assertEqual(m.bus.event_mask, 3)
        before = m.cpu.retired
        for _ in range(1000):
            m.cpu.step()
        self.assertEqual(m.cpu.retired, before)
        m.type(b"kill 1")
        self.assertEqual(m.bus.event_mask, 1)

    def test_with_an_application(self):
        # The application rests too, and reads the console while the task goes on.
        app = assemble(f"loop: LDI 10\n {SLEEP}\n LDI 65\n {PUTC}\n CALL 0x0006\n CMP 113\n JNZ loop\n RET\n",
                       origin=0x2100, max_size=255)
        for tasks in ("", ".........."):
            m = Machine({"t": f"loop: LDI 1\n {SLEEP}\n LDI 46\n {PUTC}\n JMP loop\n"}, {"app": ("P", app)})
            if tasks:
                m.type(b"bg t")
            start = len(m.bus.output)
            m.type(b"run app")
            m.tick(10)
            self.assertEqual(sorted(m.bus.output[start:]), sorted(b"run app\r\nA" + tasks.encode()))
            m.bus.incoming.extend(b"k")
            m.settle()
            m.tick(10)
            m.bus.incoming.extend(b"q")
            m.settle()
            self.assertTrue(m.bus.output.endswith(PROMPT))
            self.assertEqual(m.cpu.sp & 0xFFF0, 0x3FF0)

    def test_memory(self):
        big = " RET\n" + " .byte " + ",".join(["7"] * 256) + "\n"
        rest = f"loop: LDI 255\n {SLEEP}\n JMP loop\n"
        programs = {f"p{n}": rest + big * n for n in (1, 9, 14)} | {"quits": printer("q", 1)}
        m = Machine(programs, {"app": ("P", b"\x36" + bytes(7679)), "text": ("T", b"hi\r\n"), "old": ("P", b"\x36" * 9)})
        self.assertEqual(m.type(b"bg text"), "ERR type\r\n")
        self.assertEqual(m.type(b"bg old"), "ERR type\r\n")
        self.assertEqual(m.type(b"bg none"), "ERR no file\r\n")
        self.assertEqual(m.type(b"run app"), "")
        self.assertEqual(m.type(b"bg p14"), "OK\r\n")
        self.assertEqual(m.type(b"run"), "ERR no app\r\n")  # the task took its place
        self.assertEqual(m.type(b"run app"), "ERR memory\r\n")
        self.assertEqual(m.type(b"bg p14"), "OK\r\n")
        self.assertEqual(m.listed(), ([["1", "3000", "p14"], ["2", "2100", "p14"]], 0))
        self.assertEqual(m.type(b"bg p1"), "ERR memory\r\n")
        self.assertEqual(m.type(b"kill 2"), "OK\r\n")
        self.assertEqual(m.type(b"bg p1"), "OK\r\n")
        self.assertEqual(m.type(b"bg p1"), "OK\r\n")
        self.assertEqual(m.type(b"bg p1"), "ERR full\r\n")
        self.assertEqual(m.listed(), ([["1", "3000", "p14"], ["2", "2E00", "p1"], ["3", "2C00", "p1"]], 0xB00))
        self.assertIn("LOADED", m.type(load_command(b"\x36" * 0xB00)))
        self.assertIn("LOADED", m.type(checked_load(b"\x36" * 0xB00)))
        for size in (0xB01, 0xC00):  # refused before any of its bytes
            self.assertIn("ERR length", m.type(b"loadw\r" + size.to_bytes(2, "little")))
            self.assertNotIn("ERR", m.type(b"loadc\r" + size.to_bytes(2, "little")))
            m.tick(101)  # the rest may still be coming
            self.assertTrue(m.bus.output.endswith(b"ERR length\r\n" + PROMPT))
        # An application that ends before the task is kept, and `run` checks the same limit.
        m = Machine(programs, {"fits": ("P", b"\x36" * 0xF00), "over": ("P", b"\x36" * 0xF01)})
        m.type(b"run fits")
        self.assertEqual(m.type(b"bg p14"), "OK\r\n")
        self.assertEqual(m.type(b"run"), "")
        self.assertEqual(m.type(b"run over"), "ERR memory\r\n")
        self.assertEqual(m.type(b"run fits"), "")
        for word in (b"kill 0", b"kill 4", b"kill x"):
            self.assertEqual(m.type(word), "ERR command\r\n")
        self.assertEqual(m.type(b"kill 3"), "ERR no task\r\n")

    def test_damaged_program_does_not_start(self):
        image = build(printer("x", 200) + " RET\n" * 300)
        for at in (0, 3, 100, 299, len(image) - 1):
            fram = disk({"t": ("P", image)})
            fram[1024 + at] ^= 1
            _, out, _ = session(b"bg t\rps\rhalt\r", fram)
            self.assertRegex(out, rb"bg t\r\nERR (storage|type)\r\n")
            self.assertIn(b"ps\r\nFREE 1E00\r\n", out)

    def test_loading_and_files_while_tasks_run(self):
        image = b"\x36" + bytes(n * 5 % 256 for n in range(900))
        rest = f"loop: LDI 1\n {SLEEP}\n LDX 200\nk: INX\n JNZ k\n {YIELD}\n JMP loop\n"
        fram = disk({"r": ("P", build(rest))})
        cpu, out, _ = session(b"bg r\rbg r\r" + load_command(image) + b"store p\rsave t x\rcat t\rps\rhalt\r", fram)
        self.assertIn(b"cat t\r\nx\r\n", out)
        self.assertEqual({k: v for k, v in files(cpu.bus.fram).items() if k != "r"},
                         {"p": ("P", image), "t": ("T", b"x\r\n")})
        self.assertIn(b"1 3E00 r\r\n2 3D00 r\r\nFREE 1C00", out)

    def test_snake_leaves_the_clock_alone(self):
        m = Machine({"clock": CLOCK}, {"snake": ("P", assemble_app(ROOT / "os/apps/snake.asm"))})
        m.type(b"bg clock")
        m.type(b"run snake")
        for _ in range(8 * 26):  # until it crashes into the wall
            m.bus.gpu.events |= 1
            m.settle()
        m.bus.incoming.extend(b"q")
        m.settle()
        self.assertTrue(m.bus.output.endswith(PROMPT))
        m.tick(1000)
        self.assertEqual(bytes(m.bus.gpu.vram[0x3046:0x3050:2]), b"00:01")
        self.assertEqual(m.type(b"kill 1"), "OK\r\n")

    def test_clock(self):
        m = Machine({"clock": CLOCK.replace('"00:00"', '"59:57"')})
        def shown():
            cells = m.bus.gpu.vram[0x3046:0x3050]
            self.assertEqual(set(cells[1::2]), {0xF1})
            return bytes(cells[::2]).decode()
        m.type(b"bg clock")
        for text in ("59:57", "59:58", "59:59", "00:00", "00:01"):
            self.assertEqual(shown(), text)
            m.type(b"cls")
            m.tick(1000)
            self.assertEqual(m.bus.gpu.reg[0], 0x3B)
        for _ in range(7):
            m.tick(1000)
        self.assertEqual(shown(), "00:09")
        m.tick(1000)
        self.assertEqual(shown(), "00:10")


if __name__ == "__main__":
    unittest.main()
