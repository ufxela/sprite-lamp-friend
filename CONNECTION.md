# Sprite Projector - Connection & Pi Access Tips
# How will you connect to Raspberry Pi?

## Pi 3 Network
- Default hostname `raspberrypi` -> `pi.local` via mDNS (Avahi)
- On fresh Raspbian: sudo raspi-config -> Hostname -> change to `sprite-pi` for clarity -> reboot -> `sprite-pi.local`
- If mDNS fails on Windows: find IP via Pi HDMI: `hostname -I` shows 192.168.x.x, use `http://192.168.x.x:8080`
- Static IP optional: edit `/etc/dhcpcd.conf` static ip_address

## SSH
- Enable SSH: `sudo raspi-config nonint do_ssh 0`
- From laptop: `ssh pi@pi.local` default pass `raspberry`
- Key auth: `ssh-copy-id pi@pi.local` for Hatch VM -> Pi scp without pass
- If Pi via USB-Ethernet gadget: `ssh pi@raspberrypi.local` over link-local

## Web UI (no SSH needed)
- Pi runs Flask 0.0.0.0:8080 -> any device same Wi-Fi opens http://pi.local:8080
- Controls: calibrate, room scan, lamp blink test, voice text box
- Projection: http://pi.local:8080/projection but real projector sees localhost kiosk

## Chromium Kiosk HDMI
- install.sh sets LXDE autostart + .config/autostart desktop file
- Manually restart kiosk: `pkill chromium; DISPLAY=:0 chromium-browser --kiosk http://localhost:8080/projection &`

## Ray-Ban Meta bridge
- Phone must be same Wi-Fi as Pi
- iOS Shortcut POSTs to Pi IP not hostname (mdns in Shortcuts flaky) -> use `http://192.168.x.x:8080/api/voice`
- Android helper WS: `ws://pi.local:8080/ws/voice`

## Debug
- Logs: `journalctl -u sprite-projector -f`
- Camera test: `libcamera-hello -t 0` should show preview on HDMI (proves cam works, but will blank projector - close after)
- Projector test: `DISPLAY=:0 xrandr` lists HDMI-1 connected
- If projector shows no signal: `tvservice -s` + check hdmi_force_hotplug in /boot/config.txt

## Hatch VM -> Pi deploy
- Hatch can't directly SSH into Pi unless Pi port-forwarded
- Best: Pi pulls: `cd ~/sprite-projector && git pull && .venv/bin/pip install -r requirements.txt && sudo systemctl restart sprite-projector`
- Or scp push after adding Pi key: `scp -r ~/workspace/goals/projected-sprite-lamp-friend/files/* pi@pi.local:~/sprite-projector/`
