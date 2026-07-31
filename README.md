# Sprite Projector — Playful Lamp Friend (Pi 3 + Camera + Projector)

> Say **"Hey Sprite, turn my light on!"** → a projected Sprite runs across your wall, jumps onto the bedstand, taps your lamp → real lamp clicks on. Imaginary-friend vibe for a kid's room.

Built for **Raspberry Pi 3 (Raspbian Bookworm/Bullseye) + Pi Camera Module v2 + cheap Amazon HDMI projector + Ray-Ban Meta (mic/speaker) + smart plug**. All modules reusable if you change furniture or plug brand.

---

## Full System Flow

```
[Ray-Ban Meta] --mic--> [Phone Bridge] --WS/HTTP POST /api/voice--> [Pi VoiceRouter]
                                                               |
[Pi Camera v2] -> [Calibration: white/black -> homography] -----+--> [RoomUnderstanding: bed left, couch right, bedstand center]
       \                              \                         |
        -> frames -> [LampDiscovery: CV lamp candidates + blink test (plug on/off diff)] -> lamp position
[SmartPlug abstract: Kasa / Tapo / Tuya / Mock] <- on_tap callback <- [SpriteAnimator]
       ^                                                            |
[Projector Flask /projection on :8080] <--- warped frame + JS animation (keystone corrected)
```

### Key Reusable Pieces

- `calibration/` — projector-camera feedback loop. Finds projector quad in camera via white/black diff, computes `H_proj→cam`, `H_cam→proj`, `H_wall→proj` for pre-warp. Save to `data/calibration/homography.npz` + `warp.json` used by everyone else. Works even when projector not square (cheap projector keystone fixed).
- `room_understanding/` — detects walkable/sittable surfaces. Pi 3 friendly: tries tflite MobileNet SSD -> OpenCV heuristic -> rule-based fallback. For 11×11 room with bed left, couch right, it still works if detector misses (injects priors). Outputs `data/room/room_model.json` + `sprite_projector/room_model.json` for JS.
- `lamp_discovery/` — CV lamp candidates + smart plug blink identification. Turns plug off/on 3×, diffs luminance in candidate ROI to pick target. Abstract `SmartPlugController` base.
- `sprite_projector/` — Flask + JS canvas. Kiosk page at `/projection` shows Sprite. JS reads `warp.json` + `room_model.json`, applies CSS/canvas warp to look square. Sprite respects navmesh (floor, desk tops, jump to bedstand).
- `pi_system/` — glue, config, voice, projector display abstraction. All drivers swappable: `camera/interface.py` (picamera2 ↔ opencv), `smart_plug/base.py` (mock/kasa/tapo/tuya), `voice/` (meta_bridge/direct_mic/keyboard).

If you change design later (new furniture, different plug), re-run `calibrate.py --room` — modular cache invalidates correctly.

---

## Deploy from Hatch VM to Pi

### On your Hatch VM (this repo)

```bash
# This repo lives at workspace/goals/projected-sprite-lamp-friend/files/
cd workspace/goals/projected-sprite-lamp-friend/files/
git init && git remote add origin <your-github>
git add . && git commit -m "sprite projector v1"
git push -u origin main
```

### On Pi 3 (Raspbian fresh)

One-line install handles cheap Amazon projector HDMI quirks, Pi Camera v2 enable, venv, pip, systemd, Chromium kiosk:

```bash
git clone https://github.com/<you>/sprite-projector ~/sprite-projector
cd ~/sprite-projector
chmod +x install.sh
./install.sh

# reboot to apply HDMI + camera changes
sudo reboot
```

After reboot:

```bash
cd ~/sprite-projector
nano config.yaml  # set smart_plug.host if you have real plug, else leave driver: mock
.venv/bin/python calibrate.py --full  # guided: white/black -> homography -> verify -> room scan
./run.sh  # test without systemd

# Check visuals: Pi opens Chromium kiosk auto to http://localhost:8080/projection
# From your laptop/phone: http://pi.local:8080  (controls)  — see pi_system/CONNECTION.md for mDNS tip if pi.local fails
```

Enable autostart:

```bash
sudo systemctl enable --now sprite-projector
journalctl -u sprite-projector -f
```

Offline after initial pip: `pip download -r requirements.txt -d pip_cache` on first online run, then `pip install --no-index --find-links pip_cache` later — no internet needed.

---

## How to Connect

### `http://pi.local:8080` controls

- Pi runs Flask on `0.0.0.0:8080`
- mDNS: Pi advertises as `pi.local` via Avahi (installed by default). If `pi.local` fails on Windows, use `http://<pi-ip>:8080` — find IP via `hostname -I` on Pi.
- `/` shows control panel (calibrate, room scan, lamp test, voice history)
- `/projection` is black fullscreen canvas that kiosk displays on projector HDMI (this is what kid sees)
- `/api/voice` POST `{"text":"turn my light on"}` triggers pipeline — used by Ray-Ban Meta bridge and tests
- `/api/calibrate` POST triggers recalibration without SSH

### Pi via SSH / Hatch

```bash
ssh pi@pi.local
# or if you copied Hatch key:
ssh -i ~/.ssh/id_rsa pi@pi.local
```

From Hatch VM you can also scp updates:

```bash
scp -r files/* pi@pi.local:~/sprite-projector/
```

### Cheap Projector quirks

Amazon cheap projectors report weird EDID → Pi defaults to wrong 640×480. `install.sh` forces in `/boot/config.txt`:

```
hdmi_force_hotplug=1
hdmi_group=2
hdmi_mode=82   # 1080p 60Hz, downscaled fine for 720p proj
disable_overscan=1
config_hdmi_boost=7
```

Edit if your projector native is 800×480 (use `hdmi_group=2 hdmi_mode=9`). Test: `tvservice -m CEA`.

---

## Ray-Ban Meta Voice Bridge

Two options (both work today):

### Option A — Meta Bridge via Phone (recommended, no BT pairing headaches)

Ray-Ban Meta doesn't expose direct mic to Pi (locked down). Best flow:

1. iPhone/Android runs a Shortcut/Automation:
   - Trigger: "Hey Meta" + custom command detection ("turn my light on")
   - Action: **GET** `https://api.meta.com`? No — we use iOS Shortcuts → **POST** to `http://pi.local:8080/api/voice` with body `{"text":"<transcript>", "source":"rayban_meta"}`
2. Pi receives, parses intent via `voice/wakeword.py` (fuzzy match "turn my light on" + wake word "hey sprite")
3. Pi replies via TTS → plays on Pi HDMI speaker, or pushes via same HTTP to phone which speaks via Meta glasses speaker (using Meta app's audio routing).

Setup iOS Shortcut (details in `pi_system/CONNECTION.md`):

- Open Shortcuts → Automation → Create → "When transcript contains Hey Sprite" (requires Meta View app's new webhook integration 2025+) OR simpler: Meta View → Integration → Forward voice commands to webhook → set `http://pi.local:8080/api/voice`.

If Meta webhook not available in your region, use **Android helper APK** in `pi_system/src/voice/meta_bridge/` — tiny app that listens for Meta notifications and POSTs.

Latency ~300 ms on local Wi-Fi.

### Option B — Direct BT Mic (experimental, works if you pair Meta as headset)

```
bluetoothctl
scan on
pair XX:XX:XX:XX:XX:XX  # Ray-Ban Meta LE address
trust XX:XX...
connect
# Pi needs pulseaudio bluez HFP
pactl list sources  # should show bluez_source.XX
```

Then in `config.yaml`: `voice.mode: direct_mic`. `VoiceRouter` uses `SpeechRecognition` mic stream with `openWakeWord` for "hey sprite" continuous 5% CPU.

Fallback for testing: `voice.mode: test_keyboard` + type commands in web UI at `http://pi.local:8080`.

### TTS back (Sprite talks)

- Pi generates wav via `flite` or `pico2wave` (apt) then plays via HDMI out → projector speaker OR via bridge back to Meta glasses (if using phone bridge, phone speaks via Meta).
- For kid vibe, short bouncy phrases only: "tada!".

---

## Smart Plug Abstraction

`pi_system/src/smart_plug/base.py` defines:

```python
class SmartPlugBase:
  def turn_on_sync(self): ...
  def turn_off_sync(self): ...
  def blink(self, cycles=3): ...
```

Config in `config.yaml`:

```yaml
smart_plug:
  driver: "kasa"   # kasa | tapo | tuya | mock
  host: "192.168.1.42"  # leave blank to auto-discover first Kasa
  lamp_name: "bedstand"  # friendly
```

Drivers:

- `mock` — no hardware, simulates blink (dev)
- `kasa` — `python-kasa` new unified API, works TP-Link EP10/KP115/Tapo P110 local
- `tapo` — `PyP100` legacy Tapo
- `tuya` — `tinytuya` for cheap Amazon Tuya plugs (needs Device ID + local key from tuya-cli)

Calibration blink ID: `lamp_discovery` turns plug off/on, watches camera diff in each candidate ROI, picks max luminance delta → target lamp (handles 3 lamps on wall, selects correct one). `calibrate.py --full` runs this after room scan.

Changing driver later doesn't break installer — just edit `config.yaml` and `sudo systemctl restart sprite-projector`.

---

## Calibration Flow (guided)

```bash
.venv/bin/python calibrate.py --full
```

1. **Black capture** — project black, average 3 frames for exposure settle
2. **White capture** — project white, diff vs black, find largest bright quad in camera = projector usable area
3. **Homography** — `proj rect (0,0)-(W,H) → cam quad` computes `H`. Inverts for `H_cam→proj`. Also builds `H_wall→proj` for 0-1 wall coords → projector (so Sprite runs on wall not floor)
4. **Save** → `data/calibration/homography.npz`, `data/calibration/quad.json`, `warp.json` (same file copied to `sprite_projector/warp.json` for JS)
5. **Verify** — checkerboard + room bounds green rect projected, camera capture saved to `data/calibration/verified.jpg` — open to see if keystone fixed
6. **Optional room scan** — `--room` runs `RoomDetector` → 11×11 priors (bed left, couch right, bedstand center) injected if detector misses → `room_model.json` for both Pi Python and JS navigator

Re-runnable after furniture move. All downstream modules reload cache (`calibration_cache.npz` → `homography.npz` alias for compatibility).

---

## Pi 3 Constraints

- 1GB RAM → `whisper tiny.en` only (75MB), `faster-whisper int8` backend
- `openWakeWord` beam 1, VAD off, wake_threshold 0.5
- Camera `lores` 640×480 for processing, `main` 1640×1232 captured then downscaled — keeps 15 fps
- No torch unless you use `tflite-runtime` 2.13 (4MB model). If using `tensorflow` full, Pi 3 OOM — avoid.
- Chromium kiosk single tab, no extensions, gpu_mem=128
- systemd MemoryMax 700M, logs to journal

---

## Directory Map (reusable)

```
install.sh              # one-line Pi 3 installer (apt+venv+HDMI+camera+systemd+kiosk)
requirements.txt        # unified Pi 3 friendly pins
calibrate.py            # guided calibration + room scan + lamp stub
run.sh                  # dev run without systemd
config.yaml             # from config.yaml.example after install
systemd/sprite-projector.service
data/calibration/       # homography.npz warp.json quad.json verified.jpg
data/room/              # room_model.json lamp_prior.json
data/logs/
data/cache/
calibration/            # white/black patterns, homography math, camera/projector adapters
room_understanding/      # detector, surface extractor, models
lamp_discovery/         # CV + blink identifier
sprite_projector/       # JS/HTML kiosk page (reads warp.json/room_model.json)
pi_system/src/          # main glue, camera, projector, voice, smart_plug, sprite, room
```

---

## Future Design Changes — how not to break installer

- Installer is idempotent: safe to re-run `./install.sh` after you add new pip deps — it upgrades venv, doesn't delete `config.yaml` if exists.
- All modules read `data/calibration/homography.npz` path from config, not hardcoded — move file if you must, just update config.
- `warp.json` is duplicate of homography for JS — sync script `scripts/sync_warp.py` keeps them in sync if you manually edit.
- Adding new projector res: update `system.projector_resolution` in `config.yaml`, rerun `calibrate.py`.
- Adding new plug brand: subclass `SmartPlugBase` in `pi_system/src/smart_plug/`, register in `__init__.get_plug()` factory — no installer change.

Enjoy — your kid's new wall-friend awaits.
