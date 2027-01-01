"""Tiny two-pass assembler: labels, NAME = number, LABEL + or - a term, byte and word data.

After `.compact`, every instruction whose address is within reach takes its short form.
"""
import argparse
import ast
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from emulator.nexo8 import DATA_PAGE, ISA, JUMPS, POINTERS, ROM_SIZE

LABEL = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
EQUATE = re.compile(r"([A-Za-z_][A-Za-z_0-9]*)\s*=\s*([0-9]\w*)")


def assemble(source: str, *, origin: int = 0, max_size: int = ROM_SIZE) -> bytes:
    return assemble_with_labels(source, origin=origin, max_size=max_size)[0]


def assemble_with_labels(source: str, *, origin: int = 0,
                         max_size: int = ROM_SIZE) -> tuple[bytes, dict]:
    if not 0 <= origin < 65536 or not 1 <= max_size <= 65536 - origin:
        raise ValueError("invalid image origin/size")
    labels = {}
    records = []  # [line number, operation, argument, size], or a label
    addresses = {}
    candidates = set()  # records in their short form, possible or not
    compact = False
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
            labels[name] = None  # placed below
            records.append(name)
            line = line[label.end():].strip()
        if not line:
            continue
        parts = line.split(None, 1)
        op, arg = parts[0].upper(), parts[1].strip() if len(parts) == 2 else ""
        if line == ".compact":
            compact = True
            continue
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
            elif op in (".BYTE", ".WORD"):
                arg = arg.split(",")
                size = len(arg) * (1 if op == ".BYTE" else 2)
            else:
                opcode, width = ISA[op]
                if bool(arg) != bool(width):
                    raise ValueError("wrong number of operands")
                size = 1 + width
        except (KeyError, ValueError, SyntaxError) as e:
            raise ValueError(f"line {lineno}: {e}") from e
        if compact and op + ".S" in ISA:
            candidates.add(len(records))
            op, size = op + ".S", 2
        records.append((lineno, op, arg, size))

    def term(token):
        if LABEL.fullmatch(token):
            if token not in labels:
                raise ValueError(f"unknown label {token}")
            return labels[token]
        return int(token, 0)

    def evaluate(token):
        token = token.strip().lower()
        parts = re.fullmatch(r"(\w+)\s*([+-])\s*(\w+)", token)
        if parts:
            value = term(parts[1]) + (1 if parts[2] == "+" else -1) * term(parts[3])
        else:
            value = term(token)
        return value

    def number(token, width):
        value = evaluate(token)
        if not 0 <= value < (1 << (width * 8)):
            raise ValueError(f"operand {token} does not fit {width} bytes")
        return value.to_bytes(width, "little")

    def page(index, op):
        return addresses[index] + 1 >> 8 if op[:-2] in JUMPS else DATA_PAGE

    # Start with every candidate short and lengthen those out of reach. A record never
    # shortens again, so this ends, and in the last round every one left is in reach.
    while True:
        pc = origin
        for index, record in enumerate(records):
            if isinstance(record, str):
                labels[record] = pc
            else:
                addresses[index] = pc
                pc += record[3]
        try:
            far = {i for i in candidates if evaluate(records[i][2]) >> 8 != page(i, records[i][1])}
        except ValueError:
            break  # reported below, with its line
        if not far:
            break
        for index in far:
            lineno, op, arg, _ = records[index]
            records[index] = (lineno, op[:-2], arg, 3)
        candidates -= far
    if pc - origin > max_size:
        raise ValueError("image exceeds allowed size")

    image = bytearray()
    for index, record in enumerate(records):
        if isinstance(record, str):
            continue
        lineno, op, arg, _ = record
        try:
            if op == ".ASCII":
                image.extend(arg)
            elif op in (".BYTE", ".WORD"):
                for token in arg:
                    image.extend(number(token, 1 if op == ".BYTE" else 2))
            else:
                opcode, width = ISA[op]
                image.append(opcode)
                if op.endswith(".S"):
                    if evaluate(arg) >> 8 != page(index, op):
                        raise ValueError(f"operand {arg} is out of the page of {op}")
                    image.append(evaluate(arg) & 255)
                elif op in POINTERS:
                    if evaluate(arg) >> 8 != DATA_PAGE or evaluate(arg) & 1:
                        raise ValueError(f"pointer {arg} must be at an even address of page {DATA_PAGE:#x}")
                    image.append(evaluate(arg) & 255)
                elif width:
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
