// Fixed IP address for the XIAO ESP32-S3 camera: <hotspot network>.STATIC_IP_LAST, e.g. 192.168.236.211
// when the laptop is 192.168.236.39. The two-player server (software/two-player-controller) looks there:
// CAMERA_LAST_NUMBER in esp32_camera.py must be the same number (a test checks this).
// This is the only copy. It is used by xiao-color-camera.ino (this folder) and by the Arduino example
// CameraWebServer (see hardware/xiao-camera-webserver/README.md for where to copy it).
// Another number: #define STATIC_IP_LAST <n> above #include "static_ip.h". 0 = let the hotspot choose.
#pragma once
#include <WiFi.h>

#ifndef STATIC_IP_LAST
#define STATIC_IP_LAST 211  // last number of the camera's fixed IP address
#endif

// Call this right after the camera is connected to WiFi. It keeps the hotspot's network (phone hotspots pick
// their own numbers) and only changes the last number, then connects again with that address.
// It does nothing when the hotspot's network has no room for that number (e.g. an iPhone hotspot,
// 172.20.10.x with only 16 addresses): then the camera keeps the address the hotspot gave.
// Keep the number free: the fixed address is not checked. If another device already has it, the camera still
// connects but neither device works well. Going back to the hotspot's address only happens when the
// reconnect itself fails.
void useStaticIP(const char *ssid, const char *password) {
  if (STATIC_IP_LAST <= 0 || STATIC_IP_LAST >= 255) return;  // 0 = let the hotspot choose
  IPAddress gateway = WiFi.gatewayIP(), mask = WiFi.subnetMask(), dns = WiFi.dnsIP();
  IPAddress ip(gateway[0], gateway[1], gateway[2], STATIC_IP_LAST);
  uint8_t hostBits = ~mask[3], host = STATIC_IP_LAST & hostBits;
  bool fits = mask[0] == 255 && mask[1] == 255 && mask[2] == 255           // network ends in the last number
              && (STATIC_IP_LAST & mask[3]) == (gateway[3] & mask[3])      // same network as the hotspot
              && host != 0 && host != hostBits && ip != gateway;          // not the network/broadcast/hotspot
  if (!fits) {
    Serial.printf("Fixed IP .%d does not fit the hotspot's network (%s, mask %s); keeping %s\n", STATIC_IP_LAST,
                  gateway.toString().c_str(), mask.toString().c_str(), WiFi.localIP().toString().c_str());
    return;
  }
  if (ip == WiFi.localIP()) return;  // already has it
  WiFi.disconnect();
  delay(200);
  WiFi.config(ip, gateway, mask, dns);
  WiFi.begin(ssid, password);
  for (int i = 0; i < 30 && WiFi.status() != WL_CONNECTED; i++) delay(500);
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("Fixed IP did not work, using the address the hotspot gives.");
    WiFi.disconnect();
    delay(200);
    WiFi.config(INADDR_NONE, INADDR_NONE, INADDR_NONE);
    WiFi.begin(ssid, password);
    for (int i = 0; i < 30 && WiFi.status() != WL_CONNECTED; i++) delay(500);
  }
  Serial.print("Camera IP: ");
  Serial.println(WiFi.localIP());
}
