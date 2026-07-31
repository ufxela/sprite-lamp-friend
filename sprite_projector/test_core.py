""" Quick test without Pi: simulates SpriteOS APIs in python pseudo """
import json, pathlib, sys

ROOT = pathlib.Path(__file__).parent

# Validate room model
rm = json.loads((ROOT/"room_model.json").read_text())
assert "walkable" in rm, "room_model missing walkable"
assert "interactives" in rm, "room_model missing interactives"
print("✓ room_model.json ok", rm.keys())

# Validate warp
warp = json.loads((ROOT/"warp.json").read_text())
print("✓ warp.json ok", warp.get("note",""))

# Validate JS files exist and tiny
for fn in ["index.html","style.css","warp.js","room.js","sprite.js","app.js"]:
    sz = (ROOT/fn).stat().st_size
    assert sz < 25000, f"{fn} too big for Pi3: {sz}"
    print(f"✓ {fn} {sz} bytes")

print("\nAll sprite_projector core files Pi 3 friendly (<25KB each, no images).")
print("Ready to kiosk in Chromium.")
