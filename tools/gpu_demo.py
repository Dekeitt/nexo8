"""Build the Nexo2D demo ROM and draw its picture with the reference model.

    python3 tools/gpu_demo.py [-o demo.bin] [--png demo.png]
"""
from pathlib import Path
import argparse
import math
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.assemble import assemble

# 5x7 glyphs, one hexadecimal pair per row.
GLYPHS = {
    "A": "0E11111F111111", "B": "1E11111E11111E", "C": "0E11101010110E", "D": "1E11111111111E",
    "E": "1F10101E10101F", "F": "1F10101E101010", "G": "0E11101711110F", "H": "1111111F111111",
    "I": "0E04040404040E", "J": "0702020202120C", "K": "11121418141211", "L": "1010101010101F",
    "M": "111B1515111111", "N": "11191513111111", "O": "0E11111111110E", "P": "1E11111E101010",
    "Q": "0E11111115120D", "R": "1E11111E141211", "S": "0F10100E01011E", "T": "1F040404040404",
    "U": "1111111111110E", "V": "11111111110A04", "W": "1111111515150A", "X": "11110A040A1111",
    "Y": "11110A04040404", "Z": "1F01020408101F", "0": "0E11131519110E", "1": "040C040404040E",
    "2": "0E11010204081F", "3": "1F02040201110E", "4": "02060A121F0202", "5": "1F101E0101110E",
    "6": "0608101E11110E", "7": "1F010204080808", "8": "0E11110E11110E", "9": "0E11110F01020C",
    ".": "00000000000C0C", ",": "000000000C0408", ":": "000C0C000C0C00", "-": "0000001F000000",
    "+": "0004041F040400", "/": "00010204081000", "!": "04040404040004",
}
TEXTS = [(15, "NEXO2D GRAPHICS"), (11, "TEXT, TILES AND SPRITES"), (14, "NO FRAME BUFFER"),
         (15, "CPU HALTED - VIDEO RUNNING")]


def font():
    data = bytearray(512)               # characters 32-95
    for character, rows in GLYPHS.items():
        at = (ord(character) - 32) * 8
        data[at:at + 7] = bytes(row << 2 for row in bytes.fromhex(rows))
    return bytes(data)


def pack(rows):
    """Colour rows to bytes, two pixels each, the left one in the high half."""
    return bytes(row[i] << 4 | row[i + 1] for row in rows for i in range(0, len(row), 2))


def tiles():
    def tile(colour):
        return pack([[colour(x, y) for x in range(8)] for y in range(8)])
    hill = lambda x, y: 2 + (x * 5 + y * 3) % 7 // 5
    return b"".join([
        tile(lambda x, y: 1),                                              # sky
        tile(lambda x, y: 1 if y % 4 == 0 or (x + (y // 4) * 4) % 8 == 0 else 2 + (x ^ y) % 2),
        tile(lambda x, y: hill(x, y)),                                     # hill
        tile(lambda x, y: hill(x, y) if x + y >= 7 else 1),                # rising slope
        tile(lambda x, y: 4 if (x, y) == (3, 3) else 1),                   # star
        tile(lambda x, y: 5 if y < 2 else hill(x, y)),                     # grass
    ]).ljust(512, b"\0")


def ship():
    art = ["................", ".......66.......", "......6776......", "......6776......",
           ".....677776.....", ".....675576.....", ".....675576.....", "....67755776....",
           "...6777777776...", "..677777777776..", ".67788777788776.", "677888777788877.",
           "66..88.77.88..66", ".....99..99.....", "......9..9......", "................"]
    orb = [[0 if math.hypot(x - 7.5, y - 7.5) > 7.2 else
            1 + min(4, int(math.hypot(x - 5, y - 5) / 2.3)) for x in range(16)] for y in range(16)]
    return (pack([[int(c) if c.isdigit() else 0 for c in row] for row in art]) + pack(orb))


def sprites():
    out = bytearray()
    for n in range(64):
        if n < 30:                       # a wave of orbs in three palettes
            x, y, tile, palette = 6 + n * 10, 92 + round(26 * math.sin(n / 3)), 1, 4 + n % 3
        elif n < 33:
            x, y, tile, palette = 70 + (n - 30) * 85, 142 - (n % 2) * 14, 0, 7
        else:
            x, y, tile, palette = 0, 240, 0, 0
        out += bytes([y, x & 255, tile, (x >> 8) << 7 | palette])
    return bytes(out)


def hills():
    """Map rows 18 to 21, 64 columns: slopes, hills and a line of grass."""
    height = [round(1.6 + 1.5 * math.sin(c / 4.1) + .8 * math.sin(c / 1.9)) for c in range(64)]
    out = bytearray()
    for row in range(4):
        for column in range(64):
            level = 3 - row
            solid = height[column] > level
            slope = not solid and height[(column + 1) % 64] > level
            fall = not solid and not slope and height[column - 1] > level
            out += bytes([2 if solid else 3 if slope or fall else 0, 1 | (16 if fall else 0)])
    return bytes(out)


def palette():
    colours = [0] * 128
    def put(number, *values):
        colours[number * 16:number * 16 + len(values)] = values
    put(0, 0x000, 0x222, 0x444, 0x666, 0x888, 0xAAA, 0xCCC, 0xEEE, 0x08F, 0x0AF, 0x4CF,
        0x6EF, 0xF80, 0xFA0, 0xFD4, 0xFFF)
    put(1, 0x013, 0x013, 0x142, 0x253, 0xFFF, 0x5B4)
    put(2, 0x210, 0x420, 0x853, 0x964)
    for number, (r, g, b) in ((4, (15, 6, 5)), (5, (5, 13, 9)), (6, (7, 8, 15))):
        put(number, 0, *(sum(round(c * k / 5) << s for c, s in ((r, 8), (g, 4), (b, 0)))
                         for k in (5, 4.4, 3.6, 2.7, 1.8)))
    put(7, 0, 0, 0, 0, 0, 0x5DF, 0x99A, 0xDDE, 0xE44, 0xFB2)
    return b"".join(bytes([c & 255, c >> 8]) for c in colours)


def build():
    letters, faces, dots, land = font(), tiles(), ship(), hills()
    data = {"font": letters[:256], "font1": letters[256:], "tiles": faces[:256], "tiles1": faces[256:],
            "ship": dots, "sprites": sprites(), "hills": land[:256], "hills1": land[256:],
            "palette": palette()}
    for number, (colour, text) in enumerate(TEXTS):
        data[f"text{number}"] = b"".join(bytes([ord(c), colour]) for c in text) + b"\0"
    return assemble((ROOT / "firmware/gpu_demo.asm").read_text() + "".join(
        f"{name}: .byte {','.join(map(str, block))}\n" for name, block in data.items()))


def main():
    from emulator.gpu import GraphicsBus, save_png
    from emulator.nexo8 import CPU
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--png", type=Path)
    args = parser.parse_args()
    rom = build()
    cpu = CPU(GraphicsBus(rom))
    cpu.run()
    if args.output:
        args.output.write_bytes(rom)
    if args.png:
        save_png(args.png, cpu.bus.gpu.render())
    print(f"{len(rom)} B ROM, {cpu.retired} instructions, "
          f"{cpu.bus.gpu.words_moved} words moved without the CPU")


if __name__ == "__main__":
    main()
