"""Run a NexoOS application in the emulator, frame by frame, with scripted keys.

    python3 tools/play.py os/apps/snake.asm --frames 60 --keys 10:w,30:d --png out.png

A frame here is a wake-up: the program runs until it sleeps, so speed is not modelled.
"""
import argparse
from pathlib import Path
import sys
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from emulator.gpu import save_png
from emulator.nexo8 import CPU
from emulator.nexo8_os import MonitorBus
from tools.assemble import assemble

ROOT = Path(__file__).resolve().parents[1]
APP_ORIGIN, APP_SIZE = 0x2100, 7680


def assemble_app(path):
    return assemble(Path(path).read_text(encoding="utf-8"), origin=APP_ORIGIN, max_size=APP_SIZE)


def load_command(app):
    """What is sent to the monitor to load an application of any size."""
    if len(app) <= 255:
        return b"load\r" + bytes([len(app)]) + app
    return b"loadw\r" + len(app).to_bytes(2, "little") + app


class Player:
    def __init__(self, app, rom=None, cpu=CPU, fram=None):
        rom = rom or assemble((ROOT / "os/nexoos.asm").read_text())
        self.cpu = cpu(MonitorBus(rom, load_command(app) + b"run\r", fram))
        self.gpu = self.cpu.bus.gpu
        self.settle()

    def settle(self, budget=500_000):
        """Run until the program sleeps with nothing to do."""
        for _ in range(budget):
            self.cpu.step()
            if self.cpu.halted or self.cpu.sleeping and not self.cpu.bus.event_pending:
                return
        raise RuntimeError("the application does not sleep")

    def frame(self, keys=b""):
        self.cpu.bus.incoming.extend(keys)
        self.gpu.events |= 1
        self.settle()


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--keys", default="", help="frame:key, separated by commas")
    parser.add_argument("--png", type=Path, required=True)
    args = parser.parse_args()
    keys = dict(item.split(":", 1) for item in args.keys.split(",") if item)
    player = Player(assemble_app(args.source))
    for n in range(args.frames):
        player.frame(keys.get(str(n), "").encode())
    save_png(args.png, player.gpu.render())


if __name__ == "__main__":
    main()
