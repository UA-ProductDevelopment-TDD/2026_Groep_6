"""The camera's fixed IP is set in the camera firmware (STATIC_IP_LAST) and looked for by the server
(CAMERA_LAST_NUMBER). If one changes without the other, the server never finds the camera."""

import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))

import esp32_camera  # noqa: E402


class FixedIpTest(unittest.TestCase):
    def test_firmware_and_server_use_the_same_last_number(self):
        found = {}
        for path in (REPO / "hardware").rglob("*"):
            if path.suffix in (".h", ".ino"):
                for number in re.findall(r"#define\s+STATIC_IP_LAST\s+(\d+)", path.read_text(errors="ignore")):
                    found[str(path.relative_to(REPO))] = int(number)
        self.assertTrue(found, "no STATIC_IP_LAST found in hardware/")
        for path, number in found.items():
            self.assertEqual(number, esp32_camera.CAMERA_LAST_NUMBER, path)

    def test_only_one_copy_of_the_fixed_ip_code(self):
        copies = [str(p.relative_to(REPO)) for p in (REPO / "hardware").rglob("*")
                  if p.suffix in (".h", ".ino") and "void useStaticIP(" in p.read_text(errors="ignore")]
        self.assertEqual(copies, [str(Path("hardware/xiao-color-camera/static_ip.h"))])


if __name__ == "__main__":
    unittest.main()
