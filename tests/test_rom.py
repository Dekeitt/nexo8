import unittest
from emulator.nexo8 import ROM_SIZE
from tools.rom_image import rom_text

class RomImageTests(unittest.TestCase):
    def test_padding_and_endian(self):
        image = rom_text(bytes([0x13, 0xab])).splitlines()
        self.assertEqual(len(image), ROM_SIZE)
        self.assertEqual(image[:3], ["13", "ab", "00"])
        self.assertEqual(image[-1], "00")

    def test_full_size(self):
        image = rom_text(bytes([255])*ROM_SIZE).splitlines()
        self.assertEqual(image, ["ff"]*ROM_SIZE)

    def test_oversize(self):
        with self.assertRaises(ValueError):
            rom_text(bytes(ROM_SIZE+1))
