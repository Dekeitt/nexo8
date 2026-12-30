"""Generate a deterministic 8 KiB byte ROM hex from Nexo8 assembly."""
import argparse
from pathlib import Path
import sys
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.assemble import assemble
from emulator.nexo8 import ROM_SIZE


def rom_text(binary: bytes) -> str:
    if len(binary) > ROM_SIZE:
        raise ValueError("firmware exceeds 8 KiB ROM")
    return "".join(f"{byte:02x}\n" for byte in binary.ljust(ROM_SIZE, b"\0"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args()
    image = assemble(args.source.read_text(encoding="utf-8"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(rom_text(image), encoding="ascii")
    print(f"{len(image)} firmware bytes in {ROM_SIZE}-byte ROM -> {args.output}")


if __name__ == "__main__":
    main()
