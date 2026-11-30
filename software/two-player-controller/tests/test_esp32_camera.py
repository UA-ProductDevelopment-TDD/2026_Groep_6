"""The built-in ESP32 camera: a fake camera on this laptop gives a photo, the server must see its colour.
No real camera needed. Skipped when opencv-python is not installed."""

import asyncio
import http.server
import sys
import threading
import unittest
import unittest.mock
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


class Seen:
    """Stands in for the server: remembers the last colour the camera loop reports."""

    def __init__(self, fail_first=0):
        self.rgb = None
        self.fail_first = fail_first  # raise this many times first, like a bug in the server would

    async def __call__(self, rgb):
        if self.fail_first:
            self.fail_first -= 1
            raise RuntimeError("bug in the server")
        self.rgb = rgb


def red_photo():
    image = np.full((240, 320, 3), 200, np.uint8)  # light grey room ...
    image[60:180, 80:240] = (30, 30, 220)          # ... with a red object in the middle (BGR)
    return cv2.imencode(".jpg", image)[1].tobytes()


async def wait_for(seen, seconds=5.0):
    for _ in range(int(seconds * 10)):
        if seen.rgb:
            return
        await asyncio.sleep(0.1)


class AddressTest(unittest.TestCase):
    def test_camera_is_211_on_the_laptops_network(self):
        self.assertEqual(esp32_camera.default_urls(["192.168.236.39", "127.0.0.1"]),
                         ["http://192.168.236.211", "http://bittle-cam.local"])

    def test_no_network_still_tries_the_camera_name(self):
        self.assertEqual(esp32_camera.default_urls(["127.0.0.1"]), ["http://bittle-cam.local"])


@unittest.skipIf(cv2 is None, "opencv-python not installed")
class CameraLoopTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.server = fake_camera(red_photo())
        self.url = f"127.0.0.1:{self.server.server_port}/"  # without http:// and with a slash: still works
        self.patch = unittest.mock.patch.multiple(esp32_camera, RETRY_AFTER_S=0.1, MEASURE_EVERY_S=0.05)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.server.shutdown()

    async def run_loop(self, seen, **kwargs):
        task = asyncio.create_task(esp32_camera.camera_loop(seen, **kwargs))
        try:
            await wait_for(seen)
        finally:
            task.cancel()

    async def test_server_sees_the_colour_of_the_photo(self):
        seen = Seen()
        dead = "http://127.0.0.1:1"  # nothing listens here: the loop must go on to the next address
        await self.run_loop(seen, urls=[dead, self.url])
        self.assert_red(seen.rgb)

    async def test_looks_again_when_the_laptop_joins_the_network_later(self):
        answers = [[], [], ["http://127.0.0.1:1"], [self.url]]  # no network yet, wrong one, then the camera
        seen = Seen()
        await self.run_loop(seen, find_urls=lambda: answers.pop(0) if len(answers) > 1 else answers[0])
        self.assert_red(seen.rgb)

    async def test_keeps_going_after_an_error(self):
        seen = Seen(fail_first=2)
        await self.run_loop(seen, urls=[self.url])
        self.assert_red(seen.rgb)

    def assert_red(self, rgb):
        self.assertIsNotNone(rgb)
        r, g, b = rgb
        self.assertGreater(r, 100)
        self.assertLess(g, r / 2)
        self.assertLess(b, r / 2)


if __name__ == "__main__":
    unittest.main()
