# XIAO ESP32-S3 camera with CameraWebServer: fixed IP

The chameleon colour comes from the XIAO ESP32-S3 Sense camera running the Arduino example **CameraWebServer**
(File → Examples → ESP32 → Camera → CameraWebServer). The two-player server
(`software/two-player-controller/server.py`) fetches a photo from `http://<camera IP>/capture` by itself.

So the server always finds it, the camera gets a **fixed IP that ends in .211**, on the same network as the laptop.
On the phone hotspot that is `192.168.236.211`.

## Add the fixed IP to CameraWebServer (once)

1. Open the CameraWebServer example and **save it** somewhere (File → Save As), so you can change it.
2. Copy `hardware/xiao-color-camera/static_ip.h` into that sketch folder (next to `CameraWebServer.ino`).
   It is the same file the repo's own camera sketch uses, so there is only one copy in the repo.
3. In `CameraWebServer.ino`, add at the top, under the other `#include` lines:
   ```cpp
   #include "static_ip.h"
   ```
4. In `setup()`, find the loop that waits for WiFi and add one line right after it:
   ```cpp
   while (WiFi.status() != WL_CONNECTED) {
     delay(500);
     Serial.print(".");
   }
   useStaticIP(ssid, password);   // <-- add this line
   ```
5. Fill in your hotspot name and password in `ssid` and `password` as usual, select the camera model
   `CAMERA_MODEL_XIAO_ESP32S3` in `board_config.h` (or `camera_pins.h` in older versions), PSRAM: **OPI PSRAM**, and upload.
6. The Serial Monitor (115200 baud) prints `Camera IP: 192.168.236.211`. Open that address in the laptop's browser to check.
   If it prints `does not fit the hotspot's network` instead, the hotspot hands out too few addresses for .211
   (an iPhone hotspot does this). The camera then keeps the hotspot's address: start the server with `--camera <that address>`.

Keep .211 free: the camera does not check whether another device already has that address.

Another last number? Add `#define STATIC_IP_LAST 150` above the `#include "static_ip.h"` line, and start the
server with `--camera http://192.168.236.150` (or change `CAMERA_LAST_NUMBER` in `esp32_camera.py` too).

The repo's own camera sketch (`hardware/xiao-color-camera`) includes the same `static_ip.h`.
