"""
pair.py
Simple file-based pairing for Pi <-> cloud relay.

No hardcoded secrets, user can self-host relay.

Flow:
  1) On Pi: python -m pi_system.src.cloud.pair gen
     -> generates 6-digit code, writes data/cloud/pairing.json {code, device_id, created_at, relay_url}
     -> prints: "Give this code to your relay operator: 482910. Device: my-pi"

  2) On relay / admin side:
     POST /admin/generate-token  {"code":"482910","device_id":"my-pi"}
     -> returns {"token":"...","ok":true}
     Server stores token file or prints it.

     For local dev without server: operator can just run on laptop:
        python pair.py make-token --code 482910 --device-id my-pi
        -> writes tokens.json line and prints token (user copies)

  3) On Pi: python -m pi_system.src.cloud.pair complete --token <TOKEN>
     -> writes token to data/cloud/token.json (or path in config) {"token":...}
     Pi then CloudLink will connect.

Token file location configurable via config.yaml cloud.token_path (default data/cloud/token.json).
No DB required. For Pi 3 simplicity all JSON files.

pair.py can also be run non-interactively:
  python pair.py gen --device-id pi-11x11 --relay wss://example/ws/device
  python pair.py complete --token xyz --token-path data/cloud/token.json

SECURITY:
- 6-digit code is short-lived (10 min) - relay should enforce.
- Token is long random url-safe 32 bytes. Keep token private, don't commit.
- Code file deleted after pairing.

"""

import argparse
import json
import secrets
import string
import time
from pathlib import Path
import platform
import os

DEFAULT_PAIRING_DIR = Path("data/cloud")
DEFAULT_PAIRING_FILE = DEFAULT_PAIRING_DIR / "pairing.json"
DEFAULT_TOKEN_FILE = DEFAULT_PAIRING_DIR / "token.json"
DEFAULT_TOKENS_DB = Path("data/relay/tokens.json")  # for self-host relay example


def _rand_code(n=6):
    # Avoid confusing chars O0, use digits only
    return "".join(secrets.choice(string.digits) for _ in range(n))

def _rand_token(nbytes=32):
    return secrets.token_urlsafe(nbytes)

def gen_code(device_id=None, relay_url=None, pairing_file=DEFAULT_PAIRING_FILE):
    pairing_dir = Path(pairing_file).parent
    pairing_dir.mkdir(parents=True, exist_ok=True)
    if not device_id:
        device_id = f"pi-{platform.node() or '11x11'}"
    code = _rand_code(6)
    data = {
        "code": code,
        "device_id": device_id,
        "relay_url": relay_url or "ws://localhost:8000/ws/device",
        "created_at": time.time(),
        "expires_at": time.time() + 600,  # 10 min
    }
    Path(pairing_file).write_text(json.dumps(data, indent=2))
    print(f"[pair] Generated code: {code}")
    print(f"[pair] Device: {device_id}")
    print(f"[pair] Relay: {data['relay_url']}")
    print(f"[pair] File: {pairing_file}")
    print(f"\nGive this code to your relay admin or POST to relay:")
    print(f'  curl -X POST http://YOUR_RELAY:8000/admin/generate-token -H "Content-Type: application/json" -d \'{{"code":"{code}","device_id":"{device_id}"}}\'')
    print(f"\nThen complete with:")
    print(f'  python -m pi_system.src.cloud.pair complete --token <TOKEN_RETURNED>')
    return code

def make_token(code, device_id, tokens_db=DEFAULT_TOKENS_DB, pairing_file=DEFAULT_PAIRING_FILE):
    # Verify code file if present (local dev convenience)
    pf = Path(pairing_file)
    if pf.exists():
        try:
            j = json.loads(pf.read_text())
            if j.get("code") != code:
                print(f"[pair] Warning: code mismatch file={j.get('code')} provided={code}")
            if j.get("expires_at",0) < time.time():
                print("[pair] Warning: code expired (10m)")
            device_id = device_id or j.get("device_id")
        except Exception as e:
            print(f"[pair] pairing file read err {e}")
    if not device_id:
        device_id = f"pi-{platform.node()}"
    token = _rand_token(32)
    # store to tokens db json {device_id: token, ...} or list
    Path(tokens_db).parent.mkdir(parents=True, exist_ok=True)
    db = {}
    if Path(tokens_db).exists():
        try:
            db = json.loads(Path(tokens_db).read_text())
            if not isinstance(db, dict):
                db = {}
        except:
            db = {}
    db[device_id] = {"token": token, "created_at": time.time(), "code_used": code}
    Path(tokens_db).write_text(json.dumps(db, indent=2))
    print(f"[pair] Token for {device_id}: {token}")
    print(f"[pair] Saved to {tokens_db}")
    print(f'Relay will accept WS with {"{"}"type":"register","device_id":"{device_id}","token":"{token}"{"}"}')
    return token

def complete_pairing(token, token_path=DEFAULT_TOKEN_FILE):
    p = Path(token_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {"token": token, "created_at": time.time()}
    p.write_text(json.dumps(data, indent=2))
    # secure perms 600
    try:
        os.chmod(p, 0o600)
    except: pass
    print(f"[pair] Token saved to {token_path}")
    # cleanup pairing file
    try:
        if DEFAULT_PAIRING_FILE.exists():
            DEFAULT_PAIRING_FILE.unlink()
            print("[pair] Cleaned pairing code file")
    except: pass
    print("[pair] Done. Now run CloudLink will connect.")
    return True

def main():
    ap = argparse.ArgumentParser(description="Pi <-> Cloud pairing")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gen", help="Generate 6-digit pairing code on Pi")
    g.add_argument("--device-id", default=None)
    g.add_argument("--relay", default=None, help="relay_url wss://...")
    g.add_argument("--pairing-file", default=str(DEFAULT_PAIRING_FILE))

    m = sub.add_parser("make-token", help="Relay side: generate token for code (admin)")
    m.add_argument("--code", required=True)
    m.add_argument("--device-id", required=False, default=None)
    m.add_argument("--tokens-db", default=str(DEFAULT_TOKENS_DB))

    c = sub.add_parser("complete", help="On Pi: save token to finish pairing")
    c.add_argument("--token", required=True)
    c.add_argument("--token-path", default=str(DEFAULT_TOKEN_FILE))

    s = sub.add_parser("status", help="Show pairing & token status")

    args = ap.parse_args()
    if args.cmd == "gen":
        gen_code(args.device_id, args.relay, args.pairing_file)
    elif args.cmd == "make-token":
        make_token(args.code, args.device_id, args.tokens_db)
    elif args.cmd == "complete":
        complete_pairing(args.token, args.token_path)
    elif args.cmd == "status":
        pf = Path(DEFAULT_PAIRING_FILE)
        tf = Path(DEFAULT_TOKEN_FILE)
        print(f"Pairing file {pf}: {'exists' if pf.exists() else 'missing'}")
        if pf.exists():
            print(pf.read_text())
        print(f"Token file {tf}: {'exists' if tf.exists() else 'missing'}")
        if tf.exists():
            try:
                j=json.loads(tf.read_text()); has="yes" if j.get("token") else "no"
                print(f"  token present: {has}")
            except:
                print("  token file not json")
        # tokens db
        tdb = Path(DEFAULT_TOKENS_DB)
        print(f"Relay tokens db {tdb}: {'exists' if tdb.exists() else 'missing'}")
        if tdb.exists():
            print(f"  {len(json.loads(tdb.read_text() or '{}'))} devices")

if __name__ == "__main__":
    main()
