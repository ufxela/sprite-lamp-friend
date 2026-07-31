# Connection Story: How Hatch / Build Host Connects to Pi

You asked: *how will you connect to the raspberry pi by the way?*

Pi 3 has no Hatch agent runtime, so we use standard reusable remote workflows.

## Option A - Git Clone + SSH (simplest, reusable daily)

1. Pi and laptop on same WiFi (11x11 room). Pi hostname `sprite-pi.local` (set via `sudo raspi-config` -> hostname).
2. Enable SSH: `sudo systemctl enable ssh`
3. From Hatch build host / your laptop:
   ```bash
   git init / push this pi_system folder to a private repo (e.g. GitHub)
   # on Pi:
   git clone https://github.com/you/sprite-projector.git
   cd sprite-projector
   ./install.sh
   ```
4. Edit `config.yaml` on Pi directly via `ssh pi@sprite-pi.local` or via Web UI later.
5. Iterate: `git push`, `ssh pi@... "cd ~/sprite-projector && git pull && sudo systemctl restart sprite-projector"`

This is what we assume for now - robust, no firewall punching, works even if internet drops.

## Option B - Web UI (after boots, no SSH needed)

Pi runs Flask on `http://pi.local:8080`:

- `/api/voice` POST `{"text":"hey sprite turn my light on"}` -> triggers command (used by Meta Bridge)
- `/api/calibrate` POST -> runs projection mapping
- `/api/scene` GET -> room scene.json
- `/projection` GET -> what projector sees
- `/video_feed` GET -> current frame

You can test from laptop: `curl http://sprite-pi.local:8080/api/scene`

## Option C - Tailscale / ZeroTier (remote when not home)

If you travel with Ray-Ban Meta and want to test from Hatch cloud host:

```bash
# on Pi + laptop:
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
# now Pi has 100.x.x.x IP, reachable from anywhere
ssh pi@100.x.x.x
```

Reusability: same `config.yaml`, just `web_ui.bind=0.0.0.0`.

## Option D - VSCode Remote-SSH (dev comfort)

VSCode -> Install Remote-SSH extension -> `Remote-SSH: Connect to Host` `pi@sprite-pi.local` -> open folder `~/sprite-projector`. Edit/run/debug directly on Pi from laptop keyboard, but still Pi's hw (camera/proj).

## Ray-Ban Meta Connection

Ray-Ban Meta cannot SSH to Pi directly (closed OS). Bridge path:

- **No-code today:** iPhone Shortcut:
  1. Automation: Meta Ray-Ban receives voice?
  Actually Meta exposes "voice transcript" via Messenger? So:
  - Shortcut: "If Dictation contains 'hey sprite' -> Get Network IP of Pi -> POST http://pi.local:8080/api/voice with JSON".
  - Trigger: Triple-tap back of Ray-Ban triggers quick voice capture? Use iOS Shortcuts Bluetooth trigger.
- **Ideal near-term:** Pair Ray-Ban as BT headset to Pi (HFP):
  ```bash
  bluetoothctl
  > scan on
  > pair <RayBan MAC>
  > trust <MAC>
  # Pi pulseaudio sees bluez_source.<MAC>
  # Set config voice.mode=direct_mic
  ```
  Note: Ray-Ban Meta audio is optimized for phone; sometimes drops BT mic when phone connected. Keep phone Bluetooth off for direct mode.

- **Future Meta SDK:** Request Meta Wearable SDK (now in closed beta for Ray-Ban). It gives mic stream to Android app -> app opens WebSocket to Pi (`ws://pi.local:8765`). Our `MetaBridgeListener` already expects that WS JSON `{"text":"hey sprite ..."}`.

### Summary for build:

We do **not** need continuous Hatch->Pi connection for runtime. Pi runs autonomously via systemd, self-contained. Connection only for dev/deploy (git pull / SSH). Voice comes from glasses -> phone -> Pi local WiFi (no cloud). That keeps latency <500ms and works offline — important for kid's room.

---

## Checklist for you

- [ ] Flash Raspbian Bullseye 64-bit Lite + Desktop? Use Desktop for kiosk Chromium easiest
- [ ] `sudo raspi-config` -> Interfaces -> Enable Camera (legacy off, libcamera on)
- [ ] Connect Pi to same WiFi as projector host and phone
- [ ] Copy `config.yaml.example` -> `config.yaml`, fill smart_plug host (find via Kasa app or `kasa discover`)
- [ ] Run `./run.sh`, open `http://localhost:8080/projection` on Pi, set Chromium to kiosk
