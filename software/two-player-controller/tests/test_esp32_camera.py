"""The built-in ESP32 camera: a fake camera on this laptop gives a photo, the server must see its colour.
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


class FakeGame:
    def __init__(self):
        self.seen = None

    def camera_colour(self, rgb):
        self.seen = rgb


class AddressTest(unittest.TestCase):
    def test_camera_is_211_on_the_laptops_network(self):
        self.assertEqual(esp32_camera.default_urls(["192.168.236.39", "127.0.0.1"]), ["http://192.168.236.211"])

    def test_url_without_http(self):
        self.assertEqual(esp32_camera.clean_url("192.168.236.211/"), "http://192.168.236.211")


@unittest.skipIf(cv2 is None, "opencv-python not installed")
class CameraLoopTest(unittest.IsolatedAsyncioTestCase):
    async def test_server_sees_the_colour_of_the_photo(self):
        image = np.full((240, 320, 3), 200, np.uint8)  # light grey room ...
        image[60:180, 80:240] = (30, 30, 220)          # ... with a red object in the middle (BGR)
        server = fake_camera(cv2.imencode(".jpg", image)[1].tobytes())
        game = FakeGame()
        dead = "http://127.0.0.1:1"  # nothing listens here: the loop must go on to the next address
        task = asyncio.create_task(esp32_camera.camera_loop(game, [dead, f"http://127.0.0.1:{server.server_port}"]))
        try:
            for _ in range(50):
                if game.seen:
                    break
                await asyncio.sleep(0.1)
        finally:
            task.cancel()
            server.shutdown()
        self.assertIsNotNone(game.seen)
        r, g, b = game.seen
        self.assertGreater(r, 100)
        self.assertLess(g, r / 2)
        self.assertLess(b, r / 2)


if __name__ == "__main__":
    unittest.main()
