"""Functional reference of Nexo2D, written from docs/gpu-m4.md. Untimed: a block
move ends within the write that starts it, and a frame is rendered on request."""
from emulator.nexo8 import Bus

VRAM, REGISTERS = 0x4000, 0xFE00
WIDTH, HEIGHT = 320, 240


class GPU:
    def __init__(self, main_ram=None):
        self.vram = bytearray(32768)
        self.main_ram = main_ram if main_ram is not None else bytearray(8192)
        self.reg = bytearray(32)
        self.palette = [0] * 256
        self.events = 0
        self.words_moved = 0

    @staticmethod
    def owns(address):
        return VRAM <= address < 0xC000 or REGISTERS <= address < REGISTERS + 32

    @property
    def event_pending(self):
        return bool(self.events & self.reg[0x0F] & 7)

    def readable(self, address):
        return address < 0xC000 or address & 31 in (0x0C, 0x0D, 0x0E, 0x0F)

    def writable(self, address):
        return address < 0xC000 or address & 31 not in (0x0E, 0x13, 0x1F)

    def read(self, address):
        if address < 0xC000:
            return self.vram[address - VRAM]
        register = address & 31
        return {0x0D: self.events, 0x0F: self.reg[0x0F] & 7}.get(register, 0)

    def write(self, address, value):
        if address < 0xC000:
            self.vram[address - VRAM] = value
            return
        register = address & 31
        if register == 0x0D:
            self.events &= ~value
            return
        self.reg[register] = value
        if register == 0x12:
            index = self.reg[0x10]
            self.palette[index] = (value & 15) << 8 | self.reg[0x11]
            self.reg[0x10] = (index + 1) & 255
        elif register == 0x1E:
            self.move_block(value)

    def pair(self, low):
        return self.reg[low] | self.reg[low + 1] << 8

    def set_pair(self, low, value):
        self.reg[low], self.reg[low + 1] = value & 255, value >> 8 & 255

    def fetch(self, address):
        """A word as the block mover sees it: below 4000 is main RAM."""
        memory, size = ((self.main_ram, 8192) if address < VRAM else (self.vram, 32768))
        at = (address if address < VRAM else address - VRAM) % size & ~1
        return memory[at] | memory[at + 1] << 8

    def move_block(self, mode):
        filling, keyed, step = mode & 1, mode & 2, -2 if mode & 4 else 2
        source, target = self.pair(0x14) & 0xFFFE, self.pair(0x16) & 0xFFFE
        width, height = self.reg[0x18] or 256, self.reg[0x19] or 256
        for _ in range(height):
            for column in range(width):
                word = self.pair(0x1C) if filling else self.fetch(source)
                at = (target - VRAM) % 32768
                for byte in (0, 1):
                    for shift in (0, 4):
                        nibble = word >> (8 * byte + shift) & 15
                        if nibble or not keyed:
                            old = self.vram[at + byte]
                            self.vram[at + byte] = old & ~(15 << shift) | nibble << shift
                last = column == width - 1
                source = (source + step * (1 + last * self.reg[0x1A])) & 0xFFFF
                target = (target + step * (1 + last * self.reg[0x1B])) & 0xFFFF
                self.words_moved += 1
        if not filling:
            self.set_pair(0x14, source)
        self.set_pair(0x16, target)
        self.events |= 4

    def nibble(self, address, x):
        value = self.vram[(address + x // 2) % 32768]
        return value & 15 if x & 1 else value >> 4

    def layer_pixel(self, layer_b, x, y):
        """Palette index and colour (0-15) of one layer at a screen position."""
        control = self.reg[0]
        mono = control >> (5 if layer_b else 4) & 1
        shift = 4 if layer_b else 0
        map_base = (self.reg[2] >> shift & 7) * 4096
        patterns = (self.reg[3] >> shift & 15) * 2048
        scroll = 9 if layer_b else 6
        x = (x + self.pair(scroll)) % 512
        y = (y + self.reg[scroll + 2]) % 256
        cell = map_base + (y // 8 * 64 + x // 8) * 2
        code, attribute = self.vram[cell], self.vram[cell + 1]
        x, y = x % 8, y % 8
        if mono:
            lit = self.vram[(patterns + code * 8 + y) % 32768] >> (7 - x) & 1
            colour = attribute & 15 if lit else attribute >> 4
            return (self.reg[1] >> shift & 15) << 4 | colour, colour
        code |= (attribute >> 6) << 8
        x = 7 - x if attribute & 16 else x
        y = 7 - y if attribute & 32 else y
        colour = self.nibble(patterns + code * 32 + y * 4, x)
        return (attribute & 15) << 4 | colour, colour

    def render_line(self, y):
        """320 palette indices."""
        control = self.reg[0]
        line = [self.layer_pixel(0, x, y)[0] if control & 2 else 0 for x in range(WIDTH)]
        if control & 4:
            size = 16 if control & 64 else 8
            table = (self.reg[5] & 127) * 256
            patterns = (self.reg[4] & 15) * 2048
            for sprite in range(64):
                top, left, code, attribute = self.vram[table + sprite * 4:][:4]
                row = (y - top) % 256
                if row >= size:
                    continue
                left |= (attribute >> 7) << 8
                if size == 8:
                    code |= (attribute >> 6 & 1) << 8
                row = size - 1 - row if attribute & 32 else row
                base = patterns + code * (size * size // 2) + row * (size // 2)
                for column in range(size):
                    x = (left + column) % 512
                    source = size - 1 - column if attribute & 16 else column
                    colour = self.nibble(base, source)
                    if colour and x < WIDTH:
                        line[x] = (attribute & 15) << 4 | colour
        if control & 8:
            for x in range(WIDTH):
                index, colour = self.layer_pixel(1, x, y)
                if colour:
                    line[x] = index
        return line

    def render(self):
        """240 lines of 320 RGB444 values."""
        return [[self.palette[index] for index in self.render_line(y)]
                for y in range(HEIGHT)]


class GraphicsBus(Bus):
    """The basic machine plus Nexo2D."""
    def __post_init__(self):
        super().__post_init__()
        self.gpu = GPU(self.ram)

    @property
    def event_pending(self):
        return self.gpu.event_pending

    def read(self, address):
        if self.gpu.owns(address) and self.gpu.readable(address):
            self.reads += 1
            return self.gpu.read(address)
        return super().read(address)

    def write(self, address, value):
        if self.gpu.owns(address) and self.gpu.writable(address):
            self.writes += 1
            self.gpu.write(address, value & 255)
        else:
            super().write(address, value)


def save_png(path, frame, scale=2):
    """RGB444 lines to a PNG, without dependencies."""
    import struct
    import zlib
    rows = b"".join((b"\0" + b"".join(bytes([(p >> 8) * 17, (p >> 4 & 15) * 17, (p & 15) * 17]) * scale
                                      for p in line)) * scale for line in frame)
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", len(frame[0]) * scale, len(frame) * scale, 8, 2, 0, 0, 0)
    with open(path, "wb") as out:
        out.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
                  chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
