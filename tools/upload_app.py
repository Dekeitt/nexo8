"""Upload a trusted NexoOS application of up to 7,680 bytes over serial, verify readback.

Requires pyserial only for physical hardware. Start with a fresh prompt/reset.
The device has no process isolation or authentication; never run unknown code.
"""
import argparse
from pathlib import Path
import time

PROMPT = b"nexo> "
MAX_SIZE = 7680


def read_exact(port, count, timeout=3.0):
    data = bytearray()
    deadline = time.monotonic() + timeout
    while len(data) < count:
        if time.monotonic() >= deadline:
            raise TimeoutError("serial read timeout; reset device before retry")
        data.extend(port.read(count - len(data)))
    return bytes(data)


def read_until(port, marker, timeout=5.0, limit=4096):
    data = bytearray()
    deadline = time.monotonic() + timeout
    while len(data) < limit and time.monotonic() < deadline:
        data.extend(port.read(1))
        if data.endswith(marker):
            return bytes(data)
    raise TimeoutError(f"serial marker {marker!r} missing; reset device before retry")


def upload(port, image, name=None):
    """Load, and with a name store too, so that `run NAME` finds it after a reset."""
    if name is not None and not (1 <= len(name) <= 12 and name.isascii() and name.isprintable() and " " not in name):
        raise ValueError("a file name is 1 to 12 printable characters without spaces")
    if not 1 <= len(image) <= MAX_SIZE:
        raise ValueError(f"application must be 1..{MAX_SIZE} bytes")
    small = len(image) <= 255  # `load` also exists in older monitors
    length = len(image).to_bytes(1 if small else 2, "little")
    read_until(port, PROMPT)
    port.write(b"load\r" if small else b"loadw\r")
    response = read_until(port, b"READY\r\n")
    if b"ERR" in response:
        raise IOError("monitor rejected load")
    # Pace the stream: one byte, one exact RAM readback. Do not send LF after CR.
    for value in length + image:
        expected = bytes([value])
        port.write(expected)
        if read_exact(port, 1) != expected:
            raise IOError("readback mismatch: do not run; reset before retry")
    response = read_until(port, PROMPT)
    if response != b"\r\nLOADED\r\n" + PROMPT:
        raise IOError(f"unexpected loader response: {response!r}")
    if name is not None:
        command = b"store " + name.encode()
        for value in command + b"\r":
            port.write(bytes([value]))
            if value != 13 and read_exact(port, 1) != bytes([value]):
                raise IOError("command echo mismatch: check with ls")
        response = read_until(port, PROMPT)
        if response != b"\r\nOK\r\n" + PROMPT:
            raise IOError(f"not stored: {response!r}")
    return len(image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="device serial port")
    parser.add_argument("image", type=Path)
    parser.add_argument("--store", metavar="NAME", help="store it in the FRAM too, for `run NAME`")
    args = parser.parse_args()
    image = args.image.read_bytes()
    if not 1 <= len(image) <= MAX_SIZE:
        parser.error(f"application must be 1..{MAX_SIZE} bytes")
    try:
        import serial
    except ImportError:
        parser.error("install pyserial for physical upload")
    with serial.Serial(args.port, 115200, timeout=0.1, write_timeout=2,
                       xonxoff=False, rtscts=False, dsrdtr=False) as port:
        print("Waiting for fresh NexoOS prompt. Reset board if needed.")
        n = upload(port, image, args.store)
        print(f"Verified {n} bytes. Execute 'run{' ' + args.store if args.store else ''}' from monitor only if trusted.")


if __name__ == "__main__":
    main()
