"""Upload a trusted NexoOS application of up to 7,680 bytes over serial, checked by CRC.

Requires pyserial only for physical hardware. Start with a fresh prompt/reset.
The device has no process isolation or authentication; never run unknown code.
"""
import argparse
from binascii import crc_hqx
from pathlib import Path
import time

PROMPT = b"nexo> "
MAX_SIZE = 7680
BAUD = 115200


def fast_baud(pll=66):
    """What `fast` sets: 8 clocks per bit, with the clock that the PLL makes from 12 MHz."""
    return round(12_000_000 / 64 * (pll + 1) / 8)


def read_until(port, marker, timeout=5.0, limit=4096):
    data = bytearray()
    deadline = time.monotonic() + timeout
    while len(data) < limit and time.monotonic() < deadline:
        data.extend(port.read(1))
        if data.endswith(marker):
            return bytes(data)
    raise TimeoutError(f"serial marker {marker!r} missing; reset device before retry")


def load_command(image):
    """The line, the length, the application and the CRC of both."""
    data = len(image).to_bytes(2, "little") + image
    return b"loadc\r" + data + crc_hqx(data, 0xFFFF).to_bytes(2, "big")


def command(port, line):
    """Send a command and return its answer, without the echo of the line."""
    port.write(line + b"\r")
    response = read_until(port, PROMPT)
    if not response.startswith(line + b"\r\n"):
        raise IOError(f"command echo mismatch: {response!r}")
    return response[len(line) + 2:-len(PROMPT)]


def set_speed(port, line, baud):
    """`fast` or `slow`: the answer comes at the old speed, and the prompt at the new one."""
    port.write(line + b"\r")
    response = read_until(port, b"OK\r\n")
    if not response.endswith(line + b"\r\nOK\r\n"):
        raise IOError(f"speed not changed: {response!r}")
    port.baudrate = baud
    time.sleep(0.02)
    port.reset_input_buffer()  # the prompt may have come in between
    if command(port, b""):
        raise IOError("the port does not work at this speed: reset the board and use --slow")


def upload(port, image, name=None, baud=None):
    """Load, and with a name store too, so that `run NAME` finds it after a reset.

    With `baud`, the one of `fast`, the port goes at that speed meanwhile.
    """
    if name is not None and not (1 <= len(name) <= 12 and name.isascii() and name.isprintable() and " " not in name):
        raise ValueError("a file name is 1 to 12 printable characters without spaces")
    if not 1 <= len(image) <= MAX_SIZE:
        raise ValueError(f"application must be 1..{MAX_SIZE} bytes")
    read_until(port, PROMPT)
    if baud:
        set_speed(port, b"fast", baud)
    start = load_command(image)
    at = start.index(b"\r") + 1
    port.write(start[:at])
    read_until(port, b"READY\r\n")
    port.write(start[at:])
    response = read_until(port, PROMPT, timeout=10)
    if response == b"ERR length\r\n" + PROMPT:
        raise IOError("it does not fit: stop some task")
    if response != b"\r\nLOADED\r\n" + PROMPT:
        raise IOError(f"not loaded: {response!r}")
    if name is not None:
        response = command(port, b"store " + name.encode())
        if response != b"OK\r\n":
            raise IOError(f"not stored: {response!r}")
    if baud:
        set_speed(port, b"slow", BAUD)
    return len(image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="device serial port")
    parser.add_argument("image", type=Path)
    parser.add_argument("--store", metavar="NAME", help="store it in the FRAM too, for `run NAME`")
    parser.add_argument("--slow", action="store_true", help=f"stay at {BAUD} baud")
    parser.add_argument("--pll", type=int, default=66, help="the one the board was built with (default: 66)")
    args = parser.parse_args()
    image = args.image.read_bytes()
    if not 1 <= len(image) <= MAX_SIZE:
        parser.error(f"application must be 1..{MAX_SIZE} bytes")
    try:
        import serial
    except ImportError:
        parser.error("install pyserial for physical upload")
    with serial.Serial(args.port, BAUD, timeout=0.1, write_timeout=2,
                       xonxoff=False, rtscts=False, dsrdtr=False) as port:
        print("Waiting for fresh NexoOS prompt. Reset board if needed.")
        n = upload(port, image, args.store, None if args.slow else fast_baud(args.pll))
        print(f"Verified {n} bytes. Execute 'run{' ' + args.store if args.store else ''}' from monitor only if trusted.")


if __name__ == "__main__":
    main()
