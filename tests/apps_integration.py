"""Snake on the complete SoC: loaded through the serial pin, stored, run after a reset, and compared.

The game is played first in the emulator by the pilot of test_apps.py; the RTL gets the
same keys in the same frames and must end with the same video memory and colours.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile

from soc_integration import BACKENDS, ROOT, SOURCES, run
from test_apps import FACE, FOOD, MOVES, ROM, SNAKE, board, find, route
from test_storage import files
from tools.play import Player
from tools.rom_image import rom_text
from tools.upload_app import load_command


def play(foods):
    """Keys of each frame of a game that eats, then crashes into the wall."""
    player, keys, score, speed, moving = Player(SNAKE, ROM), [], 0, 8, "d"

    def frame(key=0):
        keys.append(key)
        if key:
            player.cpu.bus.incoming.append(key)
            player.settle()
        player.frame()

    while score < foods:
        cells = board(player)
        head, food = find(cells, FACE)[0], find(cells, FOOD)[0]
        key = route(cells, head, food, None)
        # Turning back takes two steps, so go round.
        if {key, moving} in ({"w", "s"}, {"a", "d"}):
            key = next(k for k, (dx, dy) in MOVES.items() if {k, moving} not in ({"w", "s"}, {"a", "d"})
                       and k != moving and cells[head[0] + dx, head[1] + dy] in (32, FOOD))
        frame(ord(key))
        moving = key
        for _ in range(speed - 1):
            frame()
        if tuple(a + b for a, b in zip(head, MOVES[key])) == food:
            score += 1
    while b"r:OTRA" not in bytes(player.gpu.vram[0x712:0x73E:2]):
        frame()
    return keys, player


def main():
    keys, player = play(3)
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for name, data in (("rom", ROM), ("app", load_command(SNAKE)[8:]), ("keys", bytes(keys))):
            (d / name).write_text(rom_text(data) if name == "rom" else "\n".join(f"{b:02x}" for b in data))

        def simulate(spram):
            program = d / f"{spram}.vvp"
            run(["iverilog", "-g2012", "-s", "tb_app", "-o", str(program),
                 *(f'-Ptb_app.{p}_FILE="{d / n}"' for p, n in (("ROM", "rom"), ("APP", "app"), ("KEYS", "keys"))),
                 f"-Ptb_app.APP_LEN={len(SNAKE)}", f"-Ptb_app.FRAMES={len(keys)}",
                 f"-Ptb_app.USE_SPRAM={spram}", *SOURCES, "rtl/soc/tb_app.sv"])
            return run(["vvp", str(program)], timeout=170).splitlines()

        with ThreadPoolExecutor(2) as pool:
            for spram, lines in enumerate(pool.map(simulate, BACKENDS)):
                words = [l[2:] for l in lines if l.startswith("V ")]
                assert len(words) == 16384
                for n, word in enumerate(words):
                    expected = player.gpu.vram[2 * n] | player.gpu.vram[2 * n + 1] << 8
                    if "x" in word:  # never written, so the emulator still has its zero
                        assert expected == 0 and n >= 2048, (spram, hex(2 * n), word)
                    else:
                        assert int(word, 16) == expected, (spram, hex(2 * n), word, hex(expected))
                palette = [int(l[2:], 16) for l in [l for l in lines if l.startswith("P ")][:21]]
                assert palette == player.gpu.palette[:21], spram
                fram = bytes(int(l[2:], 16) for l in lines if l.startswith("F "))
                assert files(fram) == {"app": ("P", SNAKE), "snake.hi": ("T", b"003\r\n")}, spram
                load, store, start = (next(int(l.split()[1]) for l in lines if l.startswith(name))
                                      for name in ("LOAD ", "STORE ", "RUN "))
                cycles, worst, second = next(l.split()[1:] for l in lines if l.startswith("DONE "))
                print(f"PASS snake SPRAM={spram}: {len(SNAKE)} B loaded in {load} clocks at 8 per bit, "
                      f"stored in {store}, run by name in {start}, "
                      f"{len(keys)} frames, busiest frame {second} of 210,000 clocks awake, "
                      f"and {worst} to keep the score")


if __name__ == "__main__":
    main()
