"""Functional NexoOS console. Timing is synthetic, not a UART/FPGA simulation."""
from collections import deque
from pathlib import Path
import argparse
from binascii import crc_hqx
import os
import tempfile
import sys
from emulator.gpu import GraphicsBus, save_png
from emulator.nexo8 import CPU, Fault, STATUS

PROMPT = b"nexo> "
FRAM_SIZE = 32768


class MonitorBus(GraphicsBus):
    def __init__(self, rom, incoming=b"", fram=None):
        super().__init__(rom)
        self.incoming = deque(incoming)
        self.ticks = 0
        self.snapshot = 0
        self.errors = 0
        self.event_mask = 0
        self.timer_pending = False
        self.fram = bytearray(b"\xff" * FRAM_SIZE) if fram is None else fram
        if len(self.fram) != FRAM_SIZE:
            raise ValueError("FRAM image must be exactly 32768 bytes")
        self.fram_address = 0
        self.fram_crc = 0xffff
        self.uart_last = 108  # clocks per bit, less one: 115200 baud at 12.56 MHz

    @property
    def event_status(self):
        return int(bool(self.incoming or self.errors)) | (int(self.timer_pending) << 1)

    @property
    def event_pending(self):
        return bool(self.event_status & self.event_mask) or self.gpu.event_pending

    def update_ticks(self, ticks):
        if ticks != self.ticks:
            self.timer_pending = True
        self.ticks = ticks

    def read(self, address):
        if address == STATUS:
            value = 1 | (2 if self.incoming else 0) | self.errors
        elif address == 0xff02:
            value = self.incoming.popleft() if self.incoming else 0
        elif address == 0xff04:
            self.snapshot = self.ticks & 0xffff
            value = self.snapshot & 255
        elif address == 0xff05:
            value = self.snapshot >> 8
        elif address == 0xff06:
            value = self.event_mask
        elif address == 0xff07:
            value = self.event_status
        elif address == 0xff08:
            value = self.fram_address & 255
        elif address == 0xff09:
            value = self.fram_address >> 8
        elif address == 0xff0a:
            value = self.fram[self.fram_address]
            self.fram_address = (self.fram_address + 1) & 0x7fff
            self.fram_crc = crc_hqx(bytes((value,)), self.fram_crc)
        elif address == 0xff0b:
            value = self.fram_crc & 255
        elif address == 0xff0c:
            value = self.fram_crc >> 8
        elif address == 0xff0e:
            value = self.uart_last
        else:
            return super().read(address)
        self.reads += 1
        return value

    def write(self, address, value):
        if address == 0xff03:
            if value & 1:
                self.errors = 0
            if value & 2:
                self.incoming.clear()
            self.writes += 1
        elif address == 0xff06:
            self.event_mask = value & 3
            self.writes += 1
        elif address == 0xff07:
            if value & 2:
                self.timer_pending = False
            self.writes += 1
        elif address == 0xff08:
            self.fram_address = (self.fram_address & 0x7f00) | (value & 255)
            self.writes += 1
        elif address == 0xff09:
            self.fram_address = (self.fram_address & 255) | ((value & 127) << 8)
            self.writes += 1
        elif address == 0xff0a:
            self.fram[self.fram_address] = value & 255
            self.fram_address = (self.fram_address + 1) & 0x7fff
            self.fram_crc = crc_hqx(bytes((value & 255,)), self.fram_crc)
            self.writes += 1
        elif address == 0xff0b:
            self.fram_crc = self.fram_crc & 0xff00 | value & 255
            self.writes += 1
        elif address == 0xff0c:
            self.fram_crc = self.fram_crc & 255 | (value & 255) << 8
            self.writes += 1
        elif address == 0xff0d:
            self.fram_crc = crc_hqx(bytes((value & 255,)), self.fram_crc)
            self.writes += 1
        elif address == 0xff0e:
            self.uart_last = value & 255
            self.writes += 1
        else:
            super().write(address, value)


def drive(cpu, *, prompt=False, budget=1_000_000):
    """Run until HLT, or new prompt if requested. Return peak stack bytes."""
    begin = len(cpu.bus.output)
    low_sp = cpu.sp
    idle = 0
    for _ in range(budget):
        if cpu.halted:
            return 0x4000 - low_sp
        cpu.step()
        low_sp = min(low_sp, cpu.sp)
        # Deterministic functional timer; one tick per 100 retired instructions, or at
        # once while every task sleeps.
        idle += cpu.sleeping and not cpu.bus.event_pending
        cpu.bus.update_ticks(cpu.retired // 100 + idle)
        if prompt and len(cpu.bus.output) > begin and cpu.bus.output.endswith(PROMPT):
            return 0x4000 - low_sp
    raise Fault("monitor step budget exhausted (missing command or HLT?)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--script", type=Path, help="binary input script ending in halt")
    parser.add_argument("--disk", type=Path, help="persistent 32 KiB FRAM image (created if missing)")
    parser.add_argument("--png", type=Path, help="save the final screen")
    args = parser.parse_args()
    fram = bytearray(args.disk.read_bytes()) if args.disk and args.disk.exists() else None
    cpu = CPU(MonitorBus(args.rom.read_bytes(), fram=fram))
    try:
        if args.script:
            cpu.bus.incoming.extend(args.script.read_bytes())
            drive(cpu)
            sys.stdout.buffer.write(cpu.bus.output)
        else:
            seen = 0
            while not cpu.halted:
                drive(cpu, prompt=True)
                sys.stdout.buffer.write(cpu.bus.output[seen:])
                sys.stdout.flush()
                seen = len(cpu.bus.output)
                if cpu.halted:
                    break
                line = sys.stdin.buffer.readline()
                if not line:
                    break
                cpu.bus.incoming.extend(line.rstrip(b"\r\n") + b"\r")
                # Binary load uses scripted mode or real serial uploader.
                if line.strip() == b"load":
                    print("\nUse --script or serial uploader for binary load.", file=sys.stderr)
                    break
    except Fault as e:
        parser.exit(1, f"CPU fault: {e}\n")
    finally:
        if args.png:
            save_png(args.png, cpu.bus.gpu.render())
        if args.disk:
            # Atomically publish the host snapshot at normal session exit.
            # Hardware byte-level power-loss behavior is tested separately.
            with tempfile.NamedTemporaryFile(dir=args.disk.parent, delete=False) as disk:
                disk.write(cpu.bus.fram)
                disk.flush()
                os.fsync(disk.fileno())
            os.replace(disk.name, args.disk)


if __name__ == "__main__":
    main()
