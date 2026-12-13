@echo off
rem Double-click to start the two-player server: Bluetooth to the Bittle + the ESP32 camera.
rem Extra options go after it in a command window, e.g. start.bat --camera http://192.168.236.150
cd /d "%~dp0"
python server.py --ble %*
pause
