"""Files from programs: the four services against a model, from tasks too, and the best score of Snake."""
import random
import unittest

from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, PROMPT
from tests.test_apps import FACE, SNAKE, board, find
from tests.test_storage import ROM, disk, files, load_command
from tests.test_tasks import PUTC, SLEEP, Machine
from tools.assemble import assemble
from tools.play import Player

READ, WRITE, APPEND, DELETE = 0x1B, 0x1E, 0x21, 0x24
NAME, NO_FILE, TYPE, LENGTH, FULL, STORAGE = range(1, 7)
ASK, DATA = 0x21F0, 0x2203  # neither starts a page, and the first one crosses into the next


def request(name, kind, at, size):
    return name.ljust(13, b"\0")[:13] + kind + at.to_bytes(2, "little") + size.to_bytes(2, "little")


class Caller:
    """An application at 2100 that calls a service, and what it gets back."""
    def __init__(self, fram=None):
        self.cpu = CPU(MonitorBus(ROM, fram=fram))
        while not self.cpu.sleeping:
            self.cpu.step()
        self.ram = self.cpu.bus.ram

    def call(self, service, ask, data=b""):
        code = assemble(f" LDI {ASK >> 8}\n LDX {ASK & 255}\n CALL {service}\n HLT\n", origin=0x2100, max_size=127)
        self.ram[0x100:0x100 + len(code)] = code
        self.ram[ASK - 0x2000:ASK - 0x2000 + 18] = ask
        self.ram[DATA - 0x2000:DATA - 0x2000 + len(data)] = data
        cpu = self.cpu
        cpu.pc, cpu.sleeping, cpu.sp, start = 0x2100, False, 0x4000, cpu.retired
        self.deepest = 0x4000
        while not cpu.halted:
            cpu.step()
            self.deepest = min(self.deepest, cpu.sp)
            assert cpu.retired - start < 3_000_000
        cpu.halted = False
        assert cpu.sp == 0x4000
        return (True, cpu.a << 8 | cpu.x) if cpu.c else (False, cpu.a)


class Model:
    def __init__(self):
        self.files = {}

    def blocks(self):
        return 124 - sum(-(-len(data) // 256) for _, data in self.files.values())

    def call(self, service, name, kind, data, size):
        """What it returns: True or the error, and the data read."""
        if not 1 <= len(name) <= 12 or any(not 33 <= c < 127 for c in name):
            return NAME, None
        old = self.files.get(name)
        if service == DELETE:
            return (self.files.pop(name) and True, None) if old else (NO_FILE, None)
        if kind not in (b"T", b"P"):
            return TYPE, None
        if service == READ:
            if not old:
                return NO_FILE, None
            if old[0] != kind:
                return TYPE, None
            return (True, old[1]) if len(old[1]) <= size else (LENGTH, None)
        if not size:
            return LENGTH, None
        if len(self.files) == 16:
            return FULL, None
        if service == APPEND and old:
            if old[0] != kind:
                return TYPE, None
            new, need = old[1] + data, -(-(len(old[1]) + size) // 256) - -(-len(old[1]) // 256)
        else:
            new, need = data, -(-size // 256)
        if need > self.blocks() or len(new) > 7680:
            return FULL, None
        self.files[name] = (kind, new)
        return True, None


class FileCallTests(unittest.TestCase):
    def random_calls(self, seed, sizes, count):
        rng, machine, model, seen = random.Random(seed), Caller(), Model(), set()
        names = [b"a", b"b", b"abcdefghijkl", b"abcdefghijk"] + [b"f%d" % n for n in range(16)]
        bad = [b"", b"abcdefghijklm", b"a b", b"a\x7f", b"\xe1", b"\n"]
        for _ in range(count):
            service = rng.choice([READ, READ, WRITE, WRITE, APPEND, APPEND, DELETE])
            name = rng.choice(bad) if rng.random() < .04 else rng.choice(names)
            kind = rng.choice([b"T"] * 6 + [b"P", b"X"])
            size = rng.choice(sizes)
            data = rng.randbytes(size)
            before = bytes(machine.ram[DATA - 0x2000:0x1F00])
            result, read = model.call(service, name, kind, data, size)
            got = machine.call(service, request(name, kind, DATA, size), b"" if service == READ else data)
            seen.add((service, result))
            if result is True:
                self.assertTrue(got[0], (service, name, got))
                if service == READ:
                    self.assertEqual(got[1], len(read))
                    self.assertEqual(machine.ram[DATA - 0x2000:0x1F00], read + before[len(read):])
            else:
                self.assertEqual(got, (False, result), (service, name, kind, size))
            stored = {n.encode(): (k.encode(), bytes(d)) for n, (k, d) in files(machine.cpu.bus.fram).items()}
            self.assertEqual(stored, model.files)
        return seen

    def test_small_files_against_the_model(self):
        seen = self.random_calls(1, [0, 1, 2, 255, 256, 257, 300], 330)
        for case in ((READ, True), (READ, NAME), (READ, NO_FILE), (READ, TYPE), (READ, LENGTH), (WRITE, True),
                     (WRITE, LENGTH), (WRITE, FULL), (APPEND, True), (APPEND, TYPE), (DELETE, True), (DELETE, NO_FILE)):
            self.assertIn(case, seen)

    def test_large_files_against_the_model(self):
        self.assertIn((WRITE, FULL), self.random_calls(2, [1, 2000, 4096, 7000, 7421], 40))

    def test_name_without_its_end(self):
        self.assertEqual(Caller().call(READ, request(b"abcdefghijklm", b"\0", DATA, 9)), (False, NAME))

    def test_damaged_file(self):
        fram = disk({"a": ("T", bytes(300))})
        fram[1024 + 299] ^= 1
        self.assertEqual(Caller(fram).call(READ, request(b"a", b"T", DATA, 300)), (False, STORAGE))

    def test_write_that_the_memory_refuses(self):
        machine = Caller(disk({"a": ("T", b"old")}))
        fram = machine.cpu.bus.fram
        class Stuck(bytearray):
            def __setitem__(self, at, value):
                pass
        machine.cpu.bus.fram = Stuck(fram)
        self.assertEqual(machine.call(WRITE, request(b"a", b"T", DATA, 3), b"new"), (False, STORAGE))
        self.assertEqual(files(machine.cpu.bus.fram), {"a": ("T", b"old")})

    def test_stack(self):
        machine, depth = Caller(), 0
        for service in (WRITE, APPEND, READ, DELETE):
            machine.call(service, request(b"a", b"T", DATA, 300), bytes(300))
            depth = max(depth, 0x4000 - machine.deepest)
        self.assertLessEqual(depth, 12)  # of the 32 bytes of a task


def writer(name, letter, times, service=APPEND):
    """Add a letter to a file every millisecond, and say so when it cannot."""
    return (f" LDX {times}\nagain: TXA\n PUSH\n LDA at\n TAX\n LDA at + 1\n CALL {service}\n JC fine\n LDI 33\n {PUTC}\n"
            f"fine: LDI 1\n {SLEEP}\n POP\n SUB 1\n TAX\n JNZ again\n RET\nat: .word ask\n"
            f'ask: .ascii "{name}"\n .byte {",".join("0" * (13 - len(name)))}\n .ascii "T"\n .word text, 1\n'
            f'text: .ascii "{letter}"\n')


class TaskFileTests(unittest.TestCase):
    def texts(self, machine):
        return {name: data for name, (kind, data) in files(machine.bus.fram).items() if kind == "T"}

    def test_three_tasks_and_a_line_half_typed(self):
        m = Machine({"a": writer("log", "a", 40), "b": writer("log", "b", 40), "c": writer("other", "c", 40)})
        for task in (b"bg a", b"bg b", b"bg c"):
            m.type(task)
        m.bus.incoming.extend(b"save mine hel")
        m.settle()
        m.tick(10)
        self.assertEqual(m.type(b"lo"), "OK\r\n")
        m.tick(40)
        self.assertEqual(m.listed()[0], [])
        texts = self.texts(m)
        self.assertEqual(sorted(texts.pop("log")), sorted(b"ab" * 40))
        self.assertEqual(texts, {"mine": b"hello\r\n", "other": b"c" * 40})
        self.assertNotIn(b"!", m.bus.output)

    def test_files_wait_while_the_console_loads(self):
        image = b"\x36" + bytes(n * 7 % 256 for n in range(600))
        m = Machine({"a": writer("log", "a", 200)})
        m.type(b"bg a")
        script = load_command(image)
        before = self.texts(m)["log"]
        for at in range(0, len(script), 11):  # with time to spare between the bytes
            self.assertEqual(self.texts(m)["log"], before)
            m.bus.incoming.extend(script[at:at + 11])
            m.settle()
            m.tick()
        self.assertEqual(bytes(m.bus.ram[0x100:0x100 + len(image)]), image)
        self.assertTrue(m.bus.output.endswith(b"\r\nLOADED\r\n" + PROMPT))
        m.tick(3)
        self.assertGreater(len(self.texts(m)["log"]), len(before))
        self.assertEqual(m.type(b"store p"), "OK\r\n")
        self.assertEqual(files(m.bus.fram)["p"], ("P", image))
        # A load that is given up does not leave them waiting.
        m.type(b"loadw\r\x01\x7f")
        before = self.texts(m)["log"]
        m.tick(5)
        self.assertGreater(len(self.texts(m)["log"]), len(before))


class BestScoreTests(unittest.TestCase):
    def game(self, fram, score="000", keys=b""):
        """Crash into the wall with this score; what the title said, and the disk."""
        player = Player(SNAKE, ROM, fram=fram)
        cells = board(player)
        title = "".join(chr(cells[x, 0]) for x in range(39))
        for n, digit in enumerate(score):
            player.gpu.vram[(17 + n) * 2] = ord(digit)
        if keys:
            player.frame(keys)
        else:
            for _ in range(8 * 26):
                player.frame()
        return title, player

    def test_it_is_kept(self):
        fram = None
        for before, score, after in (("000", "000", None), ("000", "012", "012"), ("012", "011", "012"),
                                     ("012", "102", "102"), ("102", "099", "102"), ("102", "103", "103")):
            title, player = self.game(fram, score)
            self.assertEqual(title, f"SERPIENTE PUNTOS 000  RECORD {before} wasd q")
            fram = player.cpu.bus.fram
            self.assertEqual(files(fram), {"snake.hi": ("T", after.encode() + b"\r\n")} if after else {})
        title, player = self.game(fram, "200", b"q")  # leaving keeps it too
        self.assertEqual(files(player.cpu.bus.fram)["snake.hi"], ("T", b"200\r\n"))
        self.assertTrue(player.cpu.bus.output.endswith(PROMPT))

    def test_again_in_the_same_run(self):
        _, player = self.game(None, "007")
        player.frame(b"r")
        self.assertEqual("".join(chr(board(player)[x, 0]) for x in range(17, 32)), "000  RECORD 007")
        self.assertEqual(find(board(player), FACE), [(13, 15)])

    def test_files_that_are_not_right(self):
        damaged = disk({"snake.hi": ("T", b"050\r\n")})
        damaged[1024 + 1] ^= 1
        for fram in (damaged, disk({"snake.hi": ("P", b"050\r\n")}), disk({"snake.hi": ("T", b"a longer text\r\n")})):
            title, player = self.game(fram, "001")
            self.assertIn("RECORD 000", title)
            self.assertEqual(files(player.cpu.bus.fram)["snake.hi"], ("T", b"001\r\n"))
        full = {f"f{n}": ("T", b"x") for n in range(16)}
        title, player = self.game(disk(full), "001")
        self.assertEqual(files(player.cpu.bus.fram), full)
        self.assertIn(b"r:OTRA", bytes(player.gpu.vram[0x712:0x73E:2]))


if __name__ == "__main__":
    unittest.main()
