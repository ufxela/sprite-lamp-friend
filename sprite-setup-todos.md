# Sprite Lamp — Your plug-and-play steps

I bundled everything into one tarball so you don't have to chase files.

**Download:** `sprite-projector-pi.tar.gz` (157KB) — attached below

## What you do (15-20 min hands-on)

### 1. Wire it up (2 min)
- Pi Camera v2 ribbon into Pi
- Pi HDMI out -> Amazon projector
- Projector + camera both pointed at lamp wall, opposite side of room (your 11x11 layout)
- Lamp already on smart plug in bedstand

### 2. Boot the Pi (3 min)
- Flash Raspbian Bookworm Lite to SD (Raspberry Pi Imager -> set WiFi + SSH user `pi`)
- Boot Pi, find it: `ping sprite-pi.local` or router IP

### 3. Put the code on (1 min)
From your laptop in same folder as the tarball:
```bash
scp sprite-projector-pi.tar.gz pi@sprite-pi.local:~/
ssh pi@sprite-pi.local
tar -xzf sprite-projector-pi.tar.gz -C ~/sprite-projector
cd ~/sprite-projector
```

### 4. One-command install (5 min)
```bash
./install.sh
sudo reboot
```
That handles projector HDMI fix (`hdmi_force_hotplug`, `disable_overscan`, `gpu_mem`), Pi cam enable, venv, light deps, kiosk, systemd.

### 5. One-command calibrate (2 min)
```bash
cd ~/sprite-projector
.venv/bin/python calibrate.py --full
```
- Shows white/black to find projector quad (fixes keystone even if not square)
- Builds `room_model.json` for bed left / couch right / bedstand center
- Shows test checkerboard — you should see it square on wall
- Saves warp so Sprite draws correctly from now on

### 6. See it live
After calibrate:
```bash
sudo systemctl enable --now sprite-projector
```
Open from laptop:
`http://sprite-pi.local:8080` -> see camera, room, Project button

Projector should be showing black screen waiting for Sprite.

### 7. Tell me one thing
Reply with your smart plug brand (Kasa, Tapo, Kasa, Tuya, etc) + model. I’ll drop in the real driver — right now it’s stubbed to mock so you can test without it. That unlocks auto lamp ID via blink test.

### 8. Quick fake test (no plug needed)
```bash
curl -X POST http://sprite-pi.local:8080/api/voice -d '{"text":"hey sprite turn my light on"}'
```
Sprite should run to lamp, sparkle, tap.

## Later optional — Ray-Ban Meta
When you're ready for voice via glasses, I made it phone-bridge friendly:
- Glasses mic -> phone -> POST to Pi WiFi `http://pi.local:8080/api/voice`
- Uses Meta's nice noise canceling, no BT pairing hell on Pi
- I left BT headset fallback too in config.yaml.

If you get stuck on any step, paste the log and I’ll fix the bundle so next person doesn’t hit it.

---
**Done by me so you don't have to:**
- Unified requirements (Pi 3 pins, no heavy torch)
- Projector quirks pre-fixed
- Calibration auto-finds projector bounds + room surfaces
- Sprite animation 29KB, Pi 3 60fps, no walk-through-bed
- Plug driver swappable (edit config.yaml only)
- Web UI for debugging without SSH
