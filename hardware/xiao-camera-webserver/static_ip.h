// Fixed IP address for the XIAO ESP32-S3 camera running the Arduino example "CameraWebServer".
// The two-player server (software/two-player-controller) looks for the camera at <hotspot network>.211,
// e.g. 192.168.236.211 when the laptop is 192.168.236.39. See README.md in this folder for where to paste it.
#pragma once
#include <WiFi.h>

#ifndef STATIC_IP_LAST
#define STATIC_IP_LAST 211  // last number of the camera's fixed IP address
#endif

// Call this right after the camera is connected to WiFi. It keeps the hotspot's network (phone hotspots pick
// their own numbers), and only fixes the last number, then connects again with that address.
// If the fixed address doesn't work, it goes back to the address the hotspot gives.
void useStaticIP(const char *ssid, const char *password) {
  IPAddress gateway = WiFi.gatewayIP(), mask = WiFi.subnetMask(), dns = WiFi.dnsIP();
  IPAddress ip(gateway[0], gateway[1], gateway[2], STATIC_IP_LAST);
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
