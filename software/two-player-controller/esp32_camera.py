"""The ESP32-S3 camera, built into the two-player server.

The XIAO ESP32-S3 Sense camera (the Arduino example CameraWebServer, or hardware/xiao-color-camera) gives one
JPEG photo on http://<camera IP>/capture. The server only asks for a photo when BOTH players press RECOGNIZE:
then it takes one photo, measures the colour in the middle (the same way as
software/chameleon-photo/webcam_to_leds.py) and the chameleon takes that colour. The rest of the time the camera
is left alone, so it doesn't heat up.

Where is the camera? The camera sketch gives itself a fixed IP that ends in .211 (STATIC_IP_LAST in the sketch),
on the same network as the laptop. So with the laptop on the phone hotspot 192.168.236.x, the camera is
192.168.236.211. The server tries <laptop network>.211 by itself; --camera URL picks another address.

Needs:  pip install opencv-python numpy pillow   (also in requirements.txt)
"""

import asyncio
import colorsys
import sys
import urllib.request
from pathlib import Path

CAMERA_LAST_NUMBER = 211  # the camera's fixed IP ends in this number (STATIC_IP_LAST in the camera sketch)
# LED colour from the photo. Camera colours are dull and greyish; the LEDs should show the colour itself, bright
# and vivid like "v red". So only the hue (which colour) is kept, the saturation is pushed up and the white part
# is left out. Change these if the LEDs look wrong:
VIVID = 4.0          # how much more vivid than the camera sees: 1 = as seen (washed out), higher = purer colour
GREY_LIMIT = 0.10    # objects with less colour than this (0-1) count as grey/white/black
GREY_LED = [60, 60, 60]  # LED colour for a grey/white object (dim white); [0, 0, 0] = LEDs off

TIMEOUT_S = 5.0           # one photo may take this long (the camera may first have to wake up)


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
        return vivid(rgb)


def vivid(rgb):
    """Camera colour [r, g, b] -> bright, saturated LED colour with the same hue (no white mixed in)."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    if s < GREY_LIMIT or max(rgb) - min(rgb) < 12:
        return list(GREY_LED)
    s = min(1.0, (s - GREY_LIMIT) / (1 - GREY_LIMIT) * VIVID)
    return [int(round(c * 255)) for c in colorsys.hsv_to_rgb(h, s, 1.0)]


class StillCamera:
    """The ESP32 camera, used only on demand: still() takes ONE photo and returns the colour in the middle.
    Between photos the server leaves the camera alone, so it can sleep and stays cool."""

    def __init__(self, urls):
        self.urls = [clean_url(url) for url in urls]
        self.url = None  # the address that worked last time
        try:
            self.camera = CameraColour()
        except ImportError as error:
            self.camera = None
            print(f"Camera off: {error}. Install it once with:  pip install -r requirements.txt")

    def ready(self):
        return self.camera is not None

    async def still(self):
        """[r, g, b] of the middle of one fresh photo. Raises OSError when no camera answers."""
        if not self.ready():
            raise OSError("opencv-python is not installed")
        error = None
        for candidate in ([self.url] if self.url else []) + [u for u in self.urls if u != self.url]:
            try:
                rgb = await asyncio.to_thread(self.camera.measure, candidate)
            except (OSError, ValueError) as problem:
                error = problem
                continue
            if candidate != self.url:
                print(f"Camera connected: {candidate}")
            self.url = candidate
            return rgb
        self.url = None
        raise OSError(f"camera not reachable at {' or '.join(self.urls)} ({error})")

    async def check(self):
        """One test photo at start-up, so you see right away whether the camera is found."""
        if not self.ready():
            return
        print("Camera: looking for it at " + " or ".join(u + "/capture" for u in self.urls))
        try:
            await self.still()
        except OSError as error:
            print(f"Camera: {error}. Is it on, and on the same hotspot as this laptop? "
                  "Open that address in a browser to check. RECOGNIZE tries again each time.")
