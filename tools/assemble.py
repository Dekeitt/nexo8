"""Tiny two-pass assembler: labels, NAME = number, integers and byte data."""
import argparse
import ast
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from emulator.nexo8 import ISA, ROM_SIZE

LABEL = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
EQUATE = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)\s*=\s*([0-9]\w*)")


def assemble(source: str, *, origin: int = 0, max_size: int = ROM_SIZE) -> bytes:
    return assemble_with_labels(source, origin=origin, max_size=max_size)[0]


def assemble_with_labels(source: str, *, origin: int = 0,
                         max_size: int = ROM_SIZE) -> tuple[bytes, dict]:
    if not 0 <= origin < 65536 or not 1 <= max_size <= 65536 - origin:
        raise ValueError("invalid image origin/size")
    labels = {}
    records = []
    pc = origin
    for lineno, line in enumerate(source.splitlines(), 1):
        # Semicolon comments are recognized outside quoted strings.
        quoted = escaped = False
        for i, char in enumerate(line):
            if escaped:
                escaped = False
            elif char == "\\" and quoted:
                escaped = True
            elif char == '"':
                quoted = not quoted
            elif char == ";" and not quoted:
                line = line[:i]
                break
        line = line.strip()
        if not line:
            continue
        equate = EQUATE.fullmatch(line)
        if equate:
            name = equate.group(1).lower()
            if name in labels:
                raise ValueError(f"line {lineno}: duplicate label {name}")
            try:
                labels[name] = int(equate.group(2), 0)
            except ValueError as e:
                raise ValueError(f"line {lineno}: {e}") from e
            continue
        label = re.match(r"^([A-Za-z_][A-Za-z_0-9]*):", line)
        if label:
            name = label.group(1).lower()
            if name in labels:
                raise ValueError(f"line {lineno}: duplicate label {name}")
            labels[name] = pc
            line = line[label.end():].strip()
        if not line:
            continue
        parts = line.split(None, 1)
        op, arg = parts[0].upper(), parts[1].strip() if len(parts) == 2 else ""
        try:
            if op == ".ASCII":
                if not arg.startswith('"'):
                    raise ValueError(".ascii requires a double-quoted string")
                data = ast.literal_eval(arg)
                if not isinstance(data, str):
                    raise ValueError(".ascii requires a string")
                data = data.encode("ascii")
                size = len(data)
                arg = data
            elif op == ".BYTE":
                arg = arg.split(",")
                size = len(arg)
            else:
                opcode, width = ISA[op]
                if bool(arg) != bool(width):
                    raise ValueError("wrong number of operands")
                size = 1 + width
        except (KeyError, ValueError, SyntaxError) as e:
            raise ValueError(f"line {lineno}: {e}") from e
        records.append((lineno, op, arg))
        pc += size
        if pc - origin > max_size:
            raise ValueError("image exceeds allowed size")

    def number(token, width):
        token = token.strip().lower()
        if LABEL.fullmatch(token):
            if token not in labels:
                raise ValueError(f"unknown label {token}")
            value = labels[token]
        else:
            value = int(token, 0)
        if not 0 <= value < (1 << (width * 8)):
            raise ValueError(f"operand {token} does not fit {width} bytes")
        return value.to_bytes(width, "little")

    image = bytearray()
    for lineno, op, arg in records:
        try:
            if op == ".ASCII":
                image.extend(arg)
            elif op == ".BYTE":
                for token in arg:
                    image.extend(number(token, 1))
            else:
                opcode, width = ISA[op]
                image.append(opcode)
                if width:
                    image.extend(number(arg, width))
        except ValueError as e:
            raise ValueError(f"line {lineno}: {e}") from e
    return bytes(image), labels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", required=True, type=Path)
    parser.add_argument("--origin", type=lambda s: int(s, 0), default=0)
    parser.add_argument("--max-size", type=lambda s: int(s, 0), default=ROM_SIZE)
    args = parser.parse_args()
    try:
        data = assemble(args.source.read_text(encoding="utf-8"), origin=args.origin, max_size=args.max_size)
    except ValueError as e:
        parser.exit(1, f"Assembly error: {e}\n")
    args.output.write_bytes(data)
    print(f"{len(data)} bytes -> {args.output}")


if __name__ == "__main__":
    main()
