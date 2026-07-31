"""
Sprite Python shim for Pi system - talks to projector web app
"""
import json, os, time, requests
from pathlib import Path

ROOT = Path(__file__).parents[2]  # actually ../../ but we are in pi_system/src/sprite? adjust
# In sprite_projector this file duplicated; flexible root resolve
def _find_root():
    for p in Path(__file__).parents:
        if (p / "index.html").exists() or (p / "sprite_projector" / "index.html").exists():
            return p
    return Path(".")
ROOT_CAND = _find_root()

class SpriteBridge:
    def __init__(self, base_url="http://localhost:8000"):
        self.base = base_url.rstrip("/")

    def set_room_model(self, model: dict):
        try:
            r = requests.post(f"{self.base}/api/room", json=model, timeout=2)
            return r.ok
        except:
            # local write fallback
            Path("room_model.json").write_text(json.dumps(model, indent=2))
            return True

    def set_warp(self, homography):
        try:
            r = requests.post(f"{self.base}/api/warp", json={"homography": homography}, timeout=2)
            return r.ok
        except:
            return False

    def lamp_on(self, lamp_id="lamp"):
        try:
            r = requests.post(f"{self.base}/api/lamp/on", json={"id": lamp_id}, timeout=3)
            return r.json()
        except Exception as e:
            print(f"[SpriteBridge] lamp_on fallback {e}")
            # allow hook
            return {"ok": True, "simulated": True}

    def lamp_sequence(self, lamp_id="lamp"):
        try:
            r = requests.post(f"{self.base}/api/demo/lamp_sequence", json={"id": lamp_id}, timeout=3)
            return r.json()
        except Exception as e:
            return {"ok": False, "err": str(e)}

# Example reusable plug hook - wire to real smart_plug driver
def make_plug_hook(driver):
    def hook(data):
        lamp_id = data.get("id","lamp")
        try:
            driver.turn_on(lamp_id)
        except:
            driver.on()
    return hook
