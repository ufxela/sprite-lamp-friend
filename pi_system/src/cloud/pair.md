# Pairing

Pi <-> Cloud token auth, no hardcoded secrets.

## 1) Gen code on Pi

```bash
cd ~/sprite-projector
.venv/bin/python -m pi_system.src.cloud.pair gen --device-id pi-11x11 --relay wss://YOUR_RELAY/ws/device
```

Output:
```
[pair] Generated code: 482910
[pair] Device: pi-11x11
```

File: `data/cloud/pairing.json` expires in 10min.

## 2) Make token (relay admin)

Local dev where relay and Pi share FS:
```bash
.venv/bin/python -m pi_system.src.cloud.pair make-token --code 482910 --device-id pi-11x11
# -> token printed, saved to data/relay/tokens.json
```

If relay is remote (Fly.io, etc):
```bash
curl -X POST https://YOUR_RELAY/admin/generate-token -H "Content-Type: application/json" -d '{"code":"482910","device_id":"pi-11x11"}'
# -> {"token":"..."}
```

## 3) Complete on Pi

```bash
.venv/bin/python -m pi_system.src.cloud.pair complete --token <TOKEN>
```

Saves 0600 perms to `data/cloud/token.json` `{"token":"..."}`

## Status

```bash
.venv/bin/python -m pi_system.src.cloud.pair status
```

## Security

- 6-digit code is just pairing intent, not auth. Token is 32B urlsafe.
- Relay verifies token per device_id. Dev mode: if no tokens.json exists, any token accepted (so first boot works).
- Token file not committed.

Cleaned pairing file after complete.

## Troubleshooting

- No token error -> run complete again
- Bad token -> relay returns `{"ok":false,"err":"bad token"}` -> regenerate
- mDNS .local not resolving on iPhone? Use IP `ws://192.168.1.42:8000/ws/device`
