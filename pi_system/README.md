# Pi System - Sprite Projector Lamp Friend

Raspberry Pi 3 + Pi Camera Module v2 + Cheap HDMI Projector + Ray-Ban Meta (mic/speaker) + Smart Plug

Implements:
- Camera feedback loop / projection mapping
- Room understanding (bed left, couch right, bedstand center)
- Auto lamp discovery via CV + blink test
- Sprite animation respecting room bounds
- Voice "Hey Sprite turn my light on" via Ray-Ban Meta bridge
- Smart plug abstraction (Kasa / Tapo)

## Architecture (reusable)

```
[Ray-Ban Meta] -(mic)-> [Phone Bridge] --WS/HTTP--> [Pi VoiceRouter] -> VoiceCommand
                                                                |
[Pi Camera] -> [Calibrator/Homography] -> [RoomAnalyzer] -> [LampDetector] -> SpriteAnimator
       \                        \                              ^
        -> frames ----------------------------------------------|
[SmartPlug Kasa/Tapo/Mock] <- on_tap callback <- SpriteAnimator.animate_to_lamp()
[Projector Flask /projection] <-- cv2 jpg current frame
```

All modules have swappable drivers:
- `camera/interface.py` -> picamera2 or cv2
- `smart_plug/base.py` -> mock/kasa/tapo/tuya
- `voice/` -> meta_bridge / direct_mic / keyboard
- `projector/display.py` -> flask kiosk or pygame (extend)

## Quickstart

On Pi:

```bash
git clone <your-repo>/sprite-projector ~/sprite-projector
cd ~/sprite-projector
chmod +x install.sh
./install.sh   # installs sysdeps + pip
nano config.yaml # set smart_plug.driver + host
./run.sh
```

Open `http://pi.local:8080/projection` in Chromium kiosk on Pi (set as autostart) — this is what the projector sees.

## Config Notes

- Room 11x11, proj/camera opposite wall. Analyzer biases lamp to center.
- `lamp_detection.blink_cycles=3` — turns plug off/on 3x to find lamp.
- For Pi 3 RAM, whisper model `tiny.en` only (150MB). If OOM: switch `stt_engine: vosk`.

## Ray-Ban Meta Voice Options

Detailed in `src/voice/wakeword.py` + `CONNECTION.md`.

1. **Meta Bridge (recommended now)**
   - iOS Shortcut automation: When "Hey Meta" heard + transcribed -> POST to Pi.
   - Or Android helper app with WS.
2. Direct BT headset (pair glasses to Pi via bluealsa, treat as mic)
3. Web UI typing for testing

## Calibration Flow

1. Place Pi + cam + projector stable, pointing at wall with lamp
2. POST /api/calibrate or run: `python -m calibration.map_test`
   - Projects white/black, finds projector quad in cam, saves homography
3. Analyze room -> scene.json
4. Lamp locate -> blink_test
5. Ready.

## Development without Pi

- Use driver=mock
- Use camera=opencv (webcam)
- Use voice=keyboard test
- Flask still serves /projection

## Systemd Autostart

```bash
sudo cp systemd/sprite-projector.service /etc/systemd/system/
sudo systemctl enable --now sprite-projector
# view logs
journalctl -u sprite-projector -f
```

## Pi 3 Performance Tips

- fps=15 max
- proc res 640x480 (cam lores)
- No torch; if you add YOLO, use tflite 1-thread int8 model < 5MB
- openWakeWord 5-10% CPU, leave wake_threshold 0.5
- FasterWhisper int8 only, beam_size 1
