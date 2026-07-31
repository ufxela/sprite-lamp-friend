# Pi <-> Cloud secure pipe

Pi 3 Raspbian, no inbound ports. Outbound wss + token auth. Swappable relay.

## Files

- `cloud_link.py` : outbound client, auto-reconnect 1s->30s exponential, heartbeat 20s, token from `data/cloud/token.json`, device_id auto hostname. Queue for uplink. No db. Uses `websockets` if installed else fallback to `websocket-client` thread.

- `pair.py` : file-based pairing. No hardcoded secrets. Code 6-digit lives 10min. Token url-safe 32B stored 0600 perms.

- `cloud_voice.py` : wake-word listener for "hey sprite". Tries openWakeWord tflite (<10% Pi3), falls back to rms energy trigger + whisper keyword filter. When woke, 4s capture, transcribe faster-whisper tiny.en if available else sends audio length placeholder to cloud for STT. Uplinks via CloudLink `{"type":"voice","text":...}`. Mic picker auto finds bluealsa (Ray-Ban Meta BT headset) first, else USB mic.

- `rpc_handler.py` : handles `{"cmd":"lamp.on"}` etc calling existing plug/sprite/room/calibrator. Returns ack dict for cloud to know lux etc.

## Why reusable

- token_path, relay_url, device_id all configurable via config.yaml `cloud:` section, can point at any relay (self-host relay example, Fly.io, Tailscale url).
- voice source swappable `mic_device: auto|bluealsa|hw:1,0|default`.
- RPC pluggable: inject plug/sprite/etc or None; missing degrades safely.
- Local fallback intact: if cloud down, Flask Web UI `/api/voice` still works as before. CloudLink logs warning and local stays.

## Setup

```
# On Pi
python -m pi_system.src.cloud.pair gen --relay ws://YOUR_RELAY:8000/ws/device
# Copy 6-digit code -> on relay:
curl -X POST http://YOUR_RELAY:8000/admin/generate-token -d '{"code":"482910","device_id":"pi-11x11"}'
# -> {"token":"xxx"}
python -m pi_system.src.cloud.pair complete --token xxx
# edit config.yaml cloud.enabled=true relay_url=...
# run:
python src/main.py
```

`src/main.py` now:
- starts CloudLink + RpcHandler + CloudVoice
- voice local inject callback also triggers same on_voice used by local http API, so cloud and local share intent parsing.

### Wake-word training

Default model stock `hey_jarvis` close phonetically. Train real "hey_sprite":
```
pip install openwakeword
oww_train --dataset ./dataset/hey_sprite_clips --model hey_sprite.tflite
```
Place .tflite or .onnx in `data/cloud/models/` and set `voice.wake_model: hey_sprite` in config.

Pi 3 CPU 5-10% idle OWW, 15-20% while transcribing 4s tiny.en 0.8-1.2s.

### Relay compatibility

Works with any WS that forwards JSON. Example relay in `files/relay/server.py` implements `/ws/device` register, `/device/{id}/cmd` POST.

No hardcoded public cloud - you can even point wss at `wss://echo.websocket.org` for testing (echo not validating token).

### Security

- outbound only, no open ports.
- token file 0600, not committed.
- relay checks token per device_id, in-memory dict, no DB.
- heartbeat ensures NAT keeps open.

### Pi 3 notes

- `websockets>=11.0` async, 2MB ram, fine.
- `openwakeword` optional commented in requirements.
- faster-whisper tiny.en int8 150MB ram, load on demand, unload after 60s idle if needed (hook TODO).

See `files/relay/README.md` for self-host relay.
