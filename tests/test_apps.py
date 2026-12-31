"""The Snake application against its rules, written again in Python, and the big loader."""
from collections import deque
from pathlib import Path
import unittest

from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus, drive
from tools.assemble import assemble
from tools.play import APP_SIZE, Player, assemble_app, load_command

ROOT = Path(__file__).resolve().parents[1]
ROM = assemble((ROOT / "os/nexoos.asm").read_text())
SNAKE = assemble_app(ROOT / "os/apps/snake.asm")
MOVES = {"w": (0, -1), "s": (0, 1), "a": (-1, 0), "d": (1, 0)}
WALL, BODY, FOOD, FACE = 1, 2, 3, 4


def board(player):
    """The text map as {(column, row): character} of the visible cells."""
    vram = player.gpu.vram
    return {(x, y): vram[y * 128 + x * 2] for y in range(30) for x in range(40)}


def find(cells, what):
    return [place for place, code in cells.items() if code == what]


def route(cells, start, goal, tail):
    """First key of a shortest path, or else of any step that does not crash."""
    free = {place for place, code in cells.items() if code in (32, FOOD) and place[1] > 0}
    came, queue = {goal: None}, deque([goal])
    while queue:
        x, y = queue.popleft()
        for key, (dx, dy) in MOVES.items():
            before = (x - dx, y - dy)
            if before == start:
                return key
            if before in free and before not in came:
                came[before] = key
                queue.append(before)
    for key, (dx, dy) in MOVES.items():
        if (start[0] + dx, start[1] + dy) in free:
            return key
    return None


class SnakeTests(unittest.TestCase):
    def test_a_whole_game_follows_the_rules(self):
        player = Player(SNAKE, ROM)
        body = [(x, 15) for x in range(10, 14)]
        score, speed, moving = 0, 8, "d"
        while True:
            cells = board(player)
            self.assertEqual(sorted(find(cells, BODY)), sorted(body[:-1]))
            self.assertEqual(find(cells, FACE), [body[-1]])
            self.assertEqual(len(find(cells, WALL)), 2 * 40 + 2 * 27)
            self.assertEqual("".join(chr(cells[x, 0]) for x in (20, 21, 22)), f"{score:03}")
            food, = find(cells, FOOD)
            # The sprite is where the food is, X bit 8 included.
            top, left, tile, attribute = player.gpu.vram[0x2100:0x2104]
            self.assertEqual((left | (attribute >> 7) << 8, top, tile), (food[0] * 8, food[1] * 8, 1))
            self.assertEqual(set(player.gpu.vram[0x2104:0x2200:4]), {240})

            key = route(cells, body[-1], food, body[0])
            if key is None or score == 40:
                break
            opposite = {"w": "s", "s": "w", "a": "d", "d": "a"}[moving]
            player.frame((opposite + key).encode())  # turning back is ignored
            moving = moving if key == opposite else key
            for _ in range(speed - 1):
                player.frame()
            body.append(tuple(a + b for a, b in zip(body[-1], MOVES[moving])))
            if body[-1] == food:
                score += 1
                speed -= score % 8 == 0 and speed > 3
            else:
                body.pop(0)
        self.assertGreaterEqual(score, 40)
        self.assertEqual(speed, 3)

    def test_crash_again_and_quit(self):
        player = Player(SNAKE, ROM)
        for _ in range(8 * 26):
            player.frame()
        self.assertIn(b"r:OTRA", bytes(player.gpu.vram[0x712:0x73E:2]))
        still = bytes(player.gpu.vram)
        player.gpu.events |= 1  # frames no longer wake it
        self.assertFalse(player.cpu.bus.event_pending)
        player.frame(b"x")
        self.assertEqual(bytes(player.gpu.vram), still)
        player.frame(b"r")
        self.assertEqual(find(board(player), FACE), [(13, 15)])
        player.frame(b"q")
        self.assertTrue(player.cpu.bus.output.endswith(b"nexo> "))
        # The monitor's screen is the one of a clean start, except for the banner.
        clean = CPU(MonitorBus(ROM, b"cls\r"))
        for _ in range(100_000):
            clean.step()
        self.assertEqual(player.cpu.sp, clean.sp)
        self.assertEqual(player.gpu.render(), clean.bus.gpu.render())


class LoaderTests(unittest.TestCase):
    def load(self, image, extra=b""):
        cpu = CPU(MonitorBus(ROM, load_command(image) + extra + b"halt\r"))
        drive(cpu)
        return cpu, bytes(cpu.bus.output)

    def test_sizes_around_every_limit(self):
        for size in (1, 255, 256, 257, 511, 512, 513, 7423, 7424, 7679, 7680):
            image = b"\x36" + bytes((n * 7 + n // 256) & 255 for n in range(1, size))
            cpu, out = self.load(image, b"run\r")
            self.assertEqual(cpu.bus.ram[0x100:0x100 + size], image, size)
            self.assertFalse(any(cpu.bus.ram[0x100 + size:0x1F00]), size)
            header = bytes([size]) if size < 256 else size.to_bytes(2, "little")
            self.assertIn(b"READY\r\n" + header + image + b"\r\nLOADED\r\nnexo> run\r\nnexo> ", out)

    def test_refused_lengths_leave_no_application(self):
        for size in (0, APP_SIZE + 1, 0x1EFF, 0x1F00, 0xFFFF):
            script = b"loadw\r" + size.to_bytes(2, "little") + b"run\rhalt\r"
            cpu = CPU(MonitorBus(ROM, script))
            drive(cpu)
            self.assertIn(b"ERR length\r\nnexo> run\r\nERR no app\r\n", bytes(cpu.bus.output), size)
            self.assertFalse(any(cpu.bus.ram[0x100:0x1F00]))


if __name__ == "__main__":
    unittest.main()
