"""The ESP32-S3 camera, built into the two-player server.

The XIAO ESP32-S3 Sense camera (the Arduino example CameraWebServer, or hardware/xiao-color-camera) gives one
JPEG photo on http://<camera IP>/capture. The server fetches a photo a few times per second, measures the colour
in the middle (the same way as software/chameleon-photo/webcam_to_leds.py) and remembers it as "the colour the
camera sees". When a player presses RECOGNIZE, the chameleon takes that colour.

Where is the camera? The camera sketch gives itself a fixed IP that ends in .211 (STATIC_IP_LAST in the sketch),
on the same network as the laptop. So with the laptop on the phone hotspot 192.168.236.x, the camera is
192.168.236.211. The server tries <laptop network>.211 by itself; --camera URL picks another address.

Needs:  pip install opencv-python numpy pillow   (also in requirements.txt)
"""

import asyncio
import sys
import urllib.request
from pathlib import Path

CAMERA_LAST_NUMBER = 211  # the camera's fixed IP ends in this number (STATIC_IP_LAST in the camera sketch)
MEASURE_EVERY_S = 0.3     # time between colour measurements
RETRY_AFTER_S = 2.0       # camera not reachable: try again after this long
TIMEOUT_S = 3.0           # one photo may take this long over WiFi


def default_urls(laptop_ips):
    """http://a.b.c.211 for every network the laptop is on (normally just the phone hotspot)."""
    urls = []
    for ip in laptop_ips:
        parts = ip.split(".")
        if len(parts) == 4 and not ip.startswith("127."):
            urls.append("http://" + ".".join(parts[:3] + [str(CAMERA_LAST_NUMBER)]))
    return urls


def clean_url(url):
    url = url.strip().rstrip("/")
    return url if url.startswith("http") else "http://" + url


class CameraColour:
    """Fetches one photo from the camera and returns the colour in the middle, as [r, g, b] (0-255)."""

    def __init__(self):
        # The colour code lives next to the webcam program, so both measure the colour in exactly the same way.
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chameleon-photo"))
        import cv2
        import numpy as np
        import webcam_to_leds

        self.cv2, self.np, self.tools = cv2, np, webcam_to_leds
        self.balance = webcam_to_leds.WhiteBalance()
        # talk to the camera directly, never through a proxy set up in Windows
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def photo(self, url):
        with self.opener.open(url + "/capture", timeout=TIMEOUT_S) as reply:
            data = reply.read()
        frame = self.cv2.imdecode(self.np.frombuffer(data, self.np.uint8), self.cv2.IMREAD_COLOR)
        if frame is None:
            raise OSError("the camera did not send a photo")
        return frame

    def measure(self, url):
        frame = self.photo(url)
        tools = self.tools
        if not self.balance.measured:
            self.balance.update(frame)  # first white balance: from the whole picture
        rgb = tools.object_colour(frame, self.balance)
        self.balance.update(frame, rgb)  # for the next measurement
        led = tools.led_colour(rgb, self.balance.white)
        return list(tools.preview(led))


async def camera_loop(game, urls):
    """Keeps game.seen up to date with the colour the camera sees. Runs next to the robot loop, forever."""
    try:
        camera = CameraColour()
    except ImportError as error:
        print(f"Camera off: {error}. Install it once with:  pip install -r requirements.txt")
        return
    urls = [clean_url(url) for url in urls]
    url, failures = None, 0
    print("Camera: looking for it at " + " or ".join(u + "/capture" for u in urls))
    while True:
        for candidate in ([url] if url else urls):
            try:
                rgb = await asyncio.to_thread(camera.measure, candidate)
            except (OSError, ValueError) as error:
                failures += 1
                if failures == 1 or failures % 30 == 0:
                    print(f"Camera not reachable at {candidate} ({error}). Is it on, and on the same hotspot "
                          "as this laptop? Open that address in a browser to check.")
                continue
            if url != candidate or failures:
                print(f"Camera connected: {candidate}")
            url, failures = candidate, 0
            game.camera_colour(rgb)
            break
        else:
            url = None  # lost it: look at all addresses again
            await asyncio.sleep(RETRY_AFTER_S)
            continue
        await asyncio.sleep(MEASURE_EVERY_S)
