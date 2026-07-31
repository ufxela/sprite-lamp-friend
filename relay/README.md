# Relay

Self-hostable pipe between Pi and cloud (me).

Pi connects outbound wss://relay/ws/device + token. No inbound ports, no NAT fiddling. Ideal for 11x11 room on home WiFi + iPhone companion for Ray-Ban Meta.

```
[Pi]
  -> wss://relay/ws/device?device_id=pi-11x11 + {"type":"register","token":"..."}
  <- {"type":"registered","ok":true}
  -> {"type":"voice","text":"hey sprite turn my light on"}
  <- {"cmd":"lamp.on"} -> executes + -> {"type":"ack","ok":true}
```

Cloud (Hatch) connects:
```
wss://relay/ws/cloud
<- voice uplinks from any device
-> {"to":"pi-11x11","payload":{"cmd":"lamp.on"}}
```

## Run

```bash
pip install fastapi uvicorn websockets
uvicorn relay.server:app --host 0.0.0.0 --port 8000 --reload
# tokens file auto at data/relay/tokens.json (dev open mode = any token accepted until first pair)
```

## Pairing

On Pi:
```
python -m pi_system.src.cloud.pair gen --device-id pi-11x11 --relay ws://YOUR_IP:8000/ws/device
# -> code 482910
```

On laptop (relay admin):
```
curl -X POST http://YOUR_IP:8000/admin/generate-token -H "Content-Type: application/json" -d '{"code":"482910","device_id":"pi-11x11"}'
# -> {"token":"abc..."}
```

On Pi complete:
```
python -m pi_system.src.cloud.pair complete --token abc...
```

Now CloudLink auto-connects.

## Endpoints

- `GET /` health + devices
- `GET /devices` list
- `POST /admin/generate-token` {code,device_id} -> {token}
- `POST /admin/revoke` {device_id}
- `POST /device/{id}/cmd` {cmd:...} -> forwards to Pi, awaits ack 8s
- `WS /ws/device` Pi side
- `WS /ws/cloud` cloud listener (Hatch) gets voice + events

## Self-host anywhere

`relay_url` is swappable in Pi config.yaml:

```yaml
cloud:
  enabled: true
  relay_url: wss://my-fly-app.fly.dev/ws/device
  token_path: data/cloud/token.json
  device_id: pi-11x11
```

Point at Fly.io, Render, or `ws://raspberrypi.local:8000/ws/device` if you stay local. Token auth works same.

No DB, in-memory + json file, easy to move to Redis later.

### Security note

This minimal example is not prod hardened. Add TLS (Caddy front), rate limit on /admin, and short-lived pairing codes enforced if Pi and relay share FS or you store codes server-side.

See `pi_system/src/cloud/README.md` for Pi side voice wake flow.
