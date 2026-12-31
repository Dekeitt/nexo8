#!/usr/bin/env python3
"""Draw a routed DEF: python3 picture.py BLOCK.def OUT.png (needs Pillow)."""
import re, sys
from PIL import Image, ImageDraw, ImageFont
import sram
WIRES = {"met1": (70, 130, 220), "met2": (200, 80, 160), "met3": (80, 190, 130), "met4": (230, 170, 60), "met5": (120, 120, 130)}

def main(source, target, side=1400):
    text = open(source).read()
    x1, y1 = map(int, re.search(r"DIEAREA \( \S+ \S+ \) \( (\S+) (\S+) \)", text).groups())
    scale = side / max(x1, y1); image = Image.new("RGB", (int(x1 * scale), int(y1 * scale)), (18, 20, 28))
    draw = ImageDraw.Draw(image)
    blocks = [(m[1].replace("\\", ""), *map(int, m.groups()[1:])) for m in re.finditer(r"- (\S+) nexo8_sram [^;]*?(?:FIXED|PLACED) \( (\d+) (\d+) \)", text)]
    for name, x, y in blocks:
        box = [x * scale, (y1 - y - sram.HEIGHT * 1000) * scale, (x + sram.WIDTH * 1000) * scale, (y1 - y) * scale]
        draw.rectangle(box, fill=(44, 50, 66), outline=(120, 130, 150), width=2)
        label = "RAM 8 KiB" if name.startswith("fabric") else f"Video {8 * int(name.split('[')[1][0])}-{8 * int(name.split('[')[1][0]) + 8} KiB"
        draw.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), label, fill=(225, 230, 240), anchor="mm", font=ImageFont.load_default(36))
    for layer in WIRES:
        if blocks and layer == "met5": continue  # Its straps would hide the blocks.
        over = Image.new("RGBA", image.size); draw = ImageDraw.Draw(over)
        for m in re.finditer(rf"(?:ROUTED|NEW) {layer} (?:(\d+) )?(?:\+ SHAPE \w+ )?(?:TAPER )?\( (\S+) (\S+)(?: \S+)? \) \( (\S+) (\S+)", text):
            wide, xa, ya, xb, yb = m.groups(); xa, ya = int(xa), int(ya); xb = xa if xb == "*" else int(xb); yb = ya if yb == "*" else int(yb)
            half = int(wide or 140) / 2
            draw.rectangle([(min(xa, xb) - half) * scale, (y1 - max(ya, yb) - half) * scale, (max(xa, xb) + half) * scale, (y1 - min(ya, yb) + half) * scale], fill=(*WIRES[layer], 90 if wide else 215))
        image.paste(over, mask=over)
    image.save(target); print(image.size)

if __name__ == "__main__": main(*sys.argv[1:])
