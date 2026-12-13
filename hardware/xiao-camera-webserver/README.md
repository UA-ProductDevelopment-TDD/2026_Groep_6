# XIAO ESP32-S3 camera with CameraWebServer: fixed IP

The chameleon colour comes from the XIAO ESP32-S3 Sense camera running the Arduino example **CameraWebServer**
(File → Examples → ESP32 → Camera → CameraWebServer). The two-player server
(`software/two-player-controller/server.py`) fetches a photo from `http://<camera IP>/capture` by itself.

So the server always finds it, the camera gets a **fixed IP that ends in .211**, on the same network as the laptop.
On the phone hotspot that is `192.168.236.211`.

## Add the fixed IP to CameraWebServer (once)

1. Open the CameraWebServer example and **save it** somewhere (File → Save As), so you can change it.
2. Copy `static_ip.h` from this folder into that sketch folder (next to `CameraWebServer.ino`).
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

Another last number? Add `#define STATIC_IP_LAST 150` above the `#include "static_ip.h"` line, and start the
server with `--camera http://192.168.236.150`.

The repo's own camera sketch (`hardware/xiao-color-camera`) has the same fixed IP built in (`STATIC_IP_LAST`).
