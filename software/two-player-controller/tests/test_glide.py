import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import server  # noqa: E402


class GlideTest(unittest.TestCase):
    def test_glides_to_the_new_angle_in_move_s(self):
        glide = server.Glide(1.0)
        self.assertEqual(glide.step("i 8 0 12 0", 0.0), "i 8 0 12 0")  # first command as is
        self.assertEqual(glide.step("i 8 40 12 0", 0.0), "i 8 0 12 0")  # new target: starts where it is
        self.assertEqual(glide.step("i 8 40 12 0", 0.5), "i 8 20 12 0")  # halfway
        self.assertTrue(glide.moving())
        self.assertEqual(glide.step("i 8 40 12 0", 1.0), "i 8 40 12 0")  # there after MOVE_S
        self.assertFalse(glide.moving())

    def test_new_target_mid_move_starts_from_the_current_angle(self):
        glide = server.Glide(1.0)
        glide.step("i 8 0", 0.0)
        glide.step("i 8 40", 0.0)
        glide.step("i 8 40", 0.5)  # at 20
        self.assertEqual(glide.step("i 8 0", 0.5), "i 8 20")  # turns around without a jump
        self.assertEqual(glide.step("i 8 0", 1.5), "i 8 0")

    def test_other_commands_pass_through(self):
        self.assertEqual(server.Glide(1.0).step("y flick", 0.0), "y flick")


if __name__ == "__main__":
    unittest.main()
