"""The built-in ESP32 camera: a fake camera on this laptop gives one photo, the server must see its colour.
No real camera needed. Skipped when opencv-python is not installed."""

import asyncio
import http.server
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import esp32_camera  # noqa: E402

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None


def fake_camera(photo):
    """A tiny web server that answers /capture with `photo` (JPEG bytes), like CameraWebServer."""

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/capture" else 404)
            self.send_header("Content-Type", "image/jpeg")
            self.end_headers()
            self.wfile.write(photo)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class AddressTest(unittest.TestCase):
    def test_camera_is_211_on_the_laptops_network(self):
        self.assertEqual(esp32_camera.default_urls(["192.168.236.39", "127.0.0.1"]), ["http://192.168.236.211"])

    def test_dull_camera_colours_become_vivid(self):
        r, g, b = esp32_camera.vivid([150, 110, 105])   # dull, pinkish red as the camera sees it
        self.assertEqual(r, 255)
        self.assertLess(max(g, b), 60)                  # hardly any white mixed in
        r, g, b = esp32_camera.vivid([90, 110, 160])    # greyish blue
        self.assertEqual(b, 255)
        self.assertLess(r, 60)
        for seen in ([200, 177, 174], [173, 131, 149]):  # very pale red, and a pink wallet in a real photo
            self.assertEqual((max(esp32_camera.vivid(seen)), min(esp32_camera.vivid(seen))), (255, 0))  # no white

    def test_grey_stays_grey(self):
        self.assertEqual(esp32_camera.vivid([128, 130, 127]), esp32_camera.GREY_LED)

    def test_url_without_http(self):
        self.assertEqual(esp32_camera.clean_url("192.168.236.211/"), "http://192.168.236.211")


@unittest.skipIf(cv2 is None, "opencv-python not installed")
class StillCameraTest(unittest.IsolatedAsyncioTestCase):
    async def test_one_photo_gives_the_colour_in_the_middle(self):
        image = np.full((240, 320, 3), 200, np.uint8)  # light grey room ...
        image[60:180, 80:240] = (30, 30, 220)          # ... with a red object in the middle (BGR)
        server = fake_camera(cv2.imencode(".jpg", image)[1].tobytes())
        dead = "http://127.0.0.1:1"  # nothing listens here: it must go on to the next address
        camera = esp32_camera.StillCamera([dead, f"http://127.0.0.1:{server.server_port}"])
        try:
            r, g, b = await camera.still()
        finally:
            server.shutdown()
        self.assertGreater(r, 100)
        self.assertLess(g, r / 2)
        self.assertLess(b, r / 2)

    async def test_no_camera_raises(self):
        camera = esp32_camera.StillCamera(["http://127.0.0.1:1"])
        with self.assertRaises(OSError):
            await camera.still()


if __name__ == "__main__":
    unittest.main()
