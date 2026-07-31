"""
cloud_link.py
Outbound WebSocket client - Pi 3 friendly, no inbound ports.

Usage:
    cfg = {relay_url:"wss://relay.example/ws/device", token_path:"data/cloud/token.json", device_id:"pi-11x11", heartbeat_s: 20}
    link = CloudLink(cfg, on_downlink=my_callback)
    asyncio.run(link.run_forever())

Token auth:
- token file JSON {"token":"..."} or plain text token
- sent in first message {"type":"register","device_id":..., "token":...} and also as Bearer in WS subprotocol header if supported.

Auto-reconnect: exponential backoff 1s,2s,5s,10s,20s,30s max, jitter 20%.
Heartbeat: ping every heartbeat_s, pong timeout.

Reusable: relay URL swappable, token path configurable, device_id any string.
Works with relay example in files/relay/server.py or any server that implements:
- accept register, if token valid -> {"type":"registered","ok":true}
- downlink msgs {"cmd":...} forwarded
- uplink msgs {"type":"voice"|"event"|"heartbeat"}.

Fallback for Pi 3 without websockets lib: tries websocket-client sync thread.
"""
import asyncio
import json
import os
import platform
import random
import time
import logging
from pathlib import Path
from typing import Callable, Optional, Dict, Any

log = logging.getLogger("cloud_link")

# try import websockets
try:
    import websockets
    from websockets.exceptions import ConnectionClosed, InvalidStatusCode
    HAS_WEBSOCKETS = True
except ImportError:
    HAS_WEBSOCKETS = False


def _load_token(token_path: str) -> Optional[str]:
    p = Path(token_path)
    if not p.exists():
        # try data/cloud/token.json fallback and .txt
        return None
    try:
        txt = p.read_text().strip()
        if not txt:
            return None
        # try json
        if txt[0] in "{[":
            try:
                data = json.loads(txt)
                if isinstance(data, dict):
                    return data.get("token") or data.get("access_token")
                return str(data)
            except:
                pass
        # handle {"token":"xxx"} plain or bare token
        # also support plain token file
        # if contains newline json fallback already done
        # remove quotes
        return txt.strip().strip('"').strip("'")
    except Exception as e:
        log.warning(f"token load failed {e}")
        return None


def _device_id_default(cfg) -> str:
    if isinstance(cfg, dict):
        did = cfg.get("device_id")
    else:
        did = getattr(cfg, "device_id", None)
    if did:
        return did
    # fallback hostname
    return f"pi-{platform.node() or '11x11'}"


class CloudLink:
    def __init__(self, cfg: Dict[str, Any], on_downlink: Callable[[Dict], Any] = None):
        """
        cfg dict or object with:
        - relay_url: wss://host/ws/device or ws://host:8000/ws/device
        - token_path: path to token file
        - device_id: optional
        - heartbeat_s: int 20
        - reconnect: bool True
        """
        if isinstance(cfg, dict):
            self.relay_url = cfg.get("relay_url") or cfg.get("url") or "ws://localhost:8000/ws/device"
            self.token_path = cfg.get("token_path", "data/cloud/token.json")
            self.device_id = _device_id_default(cfg)
            self.heartbeat_s = int(cfg.get("heartbeat_s", 20))
            self.reconnect = cfg.get("reconnect", True)
            self.enabled = cfg.get("enabled", True)
        else:
            # object (pydantic)
            self.relay_url = getattr(cfg, "relay_url", "ws://localhost:8000/ws/device")
            self.token_path = getattr(cfg, "token_path", "data/cloud/token.json")
            self.device_id = getattr(cfg, "device_id", _device_id_default(cfg))
            self.heartbeat_s = int(getattr(cfg, "heartbeat_s", 20))
            self.reconnect = getattr(cfg, "reconnect", True)
            self.enabled = getattr(cfg, "enabled", True)

        self.on_downlink = on_downlink  # callable(msg_dict) -> maybe awaitable
        self._ws = None
        self._running = False
        self._send_q: asyncio.Queue = asyncio.Queue()
        self._backoff = 1
        self._connected = False

    async def send(self, obj: Dict):
        """Enqueue uplink msg"""
        if not self._connected:
            # still queue, will send after reconnect
            await self._send_q.put(obj)
            return
        await self._send_q.put(obj)

    def send_sync(self, obj: Dict):
        """thread-safe sync wrapper"""
        try:
            loop = asyncio.get_running_loop()
            loop.call_soon_threadsafe(lambda: asyncio.create_task(self.send(obj)))
        except RuntimeError:
            # no running loop, try via queue in thread (caller should use async)
            pass

    async def run_forever(self):
        self._running = True
        if not self.enabled:
            log.info("cloud disabled in config")
            return
        while self._running:
            try:
                await self._connect_once()
            except Exception as e:
                log.warning(f"cloud connect error {e} backoff {self._backoff}s")
            if not self.reconnect:
                break
            # backoff jitter
            jitter = random.uniform(0.8, 1.2)
            await asyncio.sleep(self._backoff * jitter)
            self._backoff = min(30, self._backoff * 1.6 if self._backoff < 10 else self._backoff + 5)
            if self._backoff < 2:
                self._backoff = 2

    async def _connect_once(self):
        token = _load_token(self.token_path)
        if not token:
            log.warning(f"No token at {self.token_path}. Run pair.py gen. Waiting 15s...")
            await asyncio.sleep(15)
            return
        if not HAS_WEBSOCKETS:
            log.error("websockets library missing, pip install websockets. Trying websocket-client fallback...")
            await self._fallback_sync_thread(token)
            return

        url = self.relay_url
        # add query params for device_id to help server route before auth
        sep = "&" if "?" in url else "?"
        url_q = f"{url}{sep}device_id={self.device_id}"
        log.info(f"Connecting to {self.relay_url} as {self.device_id}")
        try:
            async with websockets.connect(url_q, ping_interval=self.heartbeat_s, ping_timeout=self.heartbeat_s*1.5) as ws:
                self._ws = ws
                self._connected = True
                self._backoff = 1
                # register
                reg = {"type":"register","device_id":self.device_id,"token":token, "meta":{"device":"pi3","room":"11x11","role":"projector"}}
                await ws.send(json.dumps(reg))
                # wait ack with timeout
                try:
                    ack_raw = await asyncio.wait_for(ws.recv(), timeout=8)
                    ack = json.loads(ack_raw) if isinstance(ack_raw,str) else {}
                    if ack.get("type")=="registered" and ack.get("ok"):
                        log.info(f"Registered {self.device_id} ok")
                    elif ack.get("ok") is False:
                        log.error(f"Register rejected: {ack}. Check token. Not retrying aggressively.")
                        await asyncio.sleep(10)
                        return
                except asyncio.TimeoutError:
                    log.warning("No register ack, continuing anyway")

                # spawn sender + receiver
                sender = asyncio.create_task(self._sender(ws))
                receiver = asyncio.create_task(self._receiver(ws))
                # heartbeat task
                async def heartbeat():
                    while True:
                        await asyncio.sleep(self.heartbeat_s)
                        try:
                            await self.send({"type":"heartbeat","device_id":self.device_id,"ts":time.time()})
                        except:
                            break
                hb = asyncio.create_task(heartbeat())

                done, pending = await asyncio.wait([sender, receiver, hb], return_when=asyncio.FIRST_COMPLETED)
                for t in pending:
                    t.cancel()
                self._connected = False
                self._ws = None
                log.info("Connection closed, will reconnect")
        except Exception as e:
            log.warning(f"ws connect loop error {e}")
            raise

    async def _sender(self, ws):
        while True:
            obj = await self._send_q.get()
            try:
                await ws.send(json.dumps(obj))
            except Exception as e:
                # requeue?
                await self._send_q.put(obj)
                raise e

    async def _receiver(self, ws):
        async for raw in ws:
            try:
                msg = json.loads(raw) if isinstance(raw,str) else json.loads(raw.decode())
            except:
                msg = {"raw": raw}
            try:
                if self.on_downlink:
                    res = self.on_downlink(msg)
                    if asyncio.iscoroutine(res):
                        await res
            except Exception as e:
                log.warning(f"downlink handler error {e}")

    # simple fallback sync client for Pi if asyncio websockets not available
    async def _fallback_sync_thread(self, token):
        import threading, queue, time
        q_out = queue.Queue()
        def sync_thread():
            try:
                import websocket  # websocket-client
                url = self.relay_url.replace("wss://","ws://") if self.relay_url else "ws://localhost:8000/ws/device"
                ws = websocket.create_connection(url, timeout=10)
                ws.send(json.dumps({"type":"register","device_id":self.device_id,"token":token}))
                # dumb loop
                while True:
                    try:
                        msg = ws.recv()
                        if msg:
                            try:
                                obj = json.loads(msg)
                                if self.on_downlink:
                                    self.on_downlink(obj)
                            except: pass
                    except: break
            except Exception as e:
                log.warning(f"fallback sync ws error {e}")
        t = threading.Thread(target=sync_thread, daemon=True)
        t.start()
        # keep asyncio alive
        while self._running:
            await asyncio.sleep(5)
