"""The ESP32-S3 camera, built into the two-player server.

The XIAO ESP32-S3 Sense camera (the Arduino example CameraWebServer, or hardware/xiao-color-camera) gives one
JPEG photo on http://<camera IP>/capture. The server fetches a photo a few times per second, measures the colour
in the middle and remembers it as "the colour the camera sees". When a player presses RECOGNIZE, the chameleon
takes that colour. Fetching and measuring is the code of software/chameleon-photo/webcam_to_leds.py
(Esp32Camera and measure), so the server and the webcam program see exactly the same colour.

Where is the camera? The camera gives itself a fixed IP that ends in .211 (STATIC_IP_LAST in
hardware/xiao-color-camera/static_ip.h), on the same network as the laptop. So with the laptop on the phone hotspot
192.168.236.x, the camera is 192.168.236.211. The server tries <laptop network>.211 by itself, and
http://bittle-cam.local (the name hardware/xiao-color-camera gives itself). --camera URL picks another address.

Needs:  pip install -r requirements.txt   (opencv-python, numpy, pillow, pyserial)
"""

import asyncio
import sys
from pathlib import Path

CAMERA_LAST_NUMBER = 211  # the camera's fixed IP ends in this number (STATIC_IP_LAST in static_ip.h, a test checks it)
CAMERA_NAME_URL = "http://bittle-cam.local"  # hardware/xiao-color-camera also answers here (mDNS)
MEASURE_EVERY_S = 0.3     # time between colour measurements
RETRY_AFTER_S = 2.0       # camera not reachable: try again after this long
TIMEOUT_S = 3.0           # one photo may take this long over WiFi


def default_urls(laptop_ips):
    """http://a.b.c.211 for every network the laptop is on (normally just the phone hotspot), then the camera's name."""
    urls = []
    for ip in laptop_ips:
        parts = ip.split(".")
        if len(parts) == 4 and not ip.startswith("127."):
            urls.append("http://" + ".".join(parts[:3] + [str(CAMERA_LAST_NUMBER)]))
    return urls + [CAMERA_NAME_URL]


def look(camera, balance, webcam):
    """One photo from the camera -> the colour for the chameleon as [r, g, b] (0-255), or None if no photo."""
    ok, frame = camera.read()
    if not ok:
        return None
    if not balance.measured:
        balance.update(frame)  # first white balance: from the whole picture, like webcam_to_leds.py
    rgb, led = webcam.measure(frame, balance)
    return list(webcam.preview(led))


async def camera_loop(report, urls=None, find_urls=None):
    """Keeps reporting the colour the camera sees: `await report(rgb)`. Runs next to the robot loop, forever.
    urls: fixed addresses (--camera). Otherwise find_urls() gives the addresses to try; it is asked again every
    time the camera is not found, so a laptop that joins the hotspot after starting the server still finds it."""
    try:
        # the colour code lives next to the webcam program
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "chameleon-photo"))
        import webcam_to_leds as webcam
    except ImportError as error:
        print(f"Camera off: {error}. Install it once with:  pip install -r requirements.txt")
        return
    balance = webcam.WhiteBalance()
    cameras = {}  # url -> Esp32Camera; each remembers its own failures, so it doesn't print every try
    found, searched = None, None
    while True:
        try:
            if found:
                candidates = [found]
            else:
                candidates = [cameras.setdefault(url, webcam.Esp32Camera(url, TIMEOUT_S, tries=1))
                              for url in (urls or find_urls())]
                names = [camera.url for camera in candidates]
                if names != searched:
                    print("Camera: looking for it at " + (" or ".join(n + "/capture" for n in names) or
                                                          "(nowhere: is this laptop on the hotspot?)"))
                    searched = names
            for camera in candidates:
                rgb = await asyncio.to_thread(look, camera, balance, webcam)
                if rgb is not None:
                    break
            else:
                if found:
                    print(f"Camera lost at {found.url}, looking for it again.")
                found = None
                await asyncio.sleep(RETRY_AFTER_S)
                continue
            if found is not camera:
                print(f"Camera connected: {camera.url}")
                found = camera
            await report(rgb)
        except Exception as error:  # never stop without a word: the game goes on, the camera tries again
            print(f"Camera problem: {error!r}. Trying again.")
            found = None
            await asyncio.sleep(RETRY_AFTER_S)
            continue
        await asyncio.sleep(MEASURE_EVERY_S)
