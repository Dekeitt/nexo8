#!/usr/bin/env python3
"""Assemble a NexoOS program that can also run in the background, wherever there is room.

The image starts with JMP, "N8" and its length, and ends with the offsets of the high
bytes to change when it is not at 2100. `run` ignores all that. The source needs no
header; its variables must be its own bytes, because every task shares 2040 to 20FF.
"""
import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.assemble import assemble

APP_BASE, APP_SIZE = 0x2100, 7680


def build(source):
    source = ('task_base: JMP task_main\n .ascii "N8"\n .word task_length - task_base\n .compact\ntask_main:\n'
              + source + "\ntask_length:\n")
    # An address of its own is a byte that follows the page where it is assembled.
    here, there = (assemble(source, origin=APP_BASE + page * 256, max_size=APP_SIZE) for page in (0, 1))
    moved = [n for n, (a, b) in enumerate(zip(here, there)) if a != b]
    if len(here) != len(there) or any(there[n] - here[n] != 1 for n in moved):
        raise ValueError("the program depends on its address in some way other than a high byte")
    image = here + b"".join(n.to_bytes(2, "little") for n in moved)
    if len(image) > APP_SIZE:
        raise ValueError("the program and its list of addresses exceed 7,680 bytes")
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        image = build(args.source.read_text(encoding="utf-8"))
    except ValueError as e:
        parser.exit(1, f"{e}\n")
    args.output.write_bytes(image)
    print(f"{len(image)} bytes -> {args.output}")


if __name__ == "__main__":
    main()
