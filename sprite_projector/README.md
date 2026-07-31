# Sprite Projector — Playful Projected Friend

Fullscreen web-based projector app for Pi 3 + cheap Amazon projector. No hardcoded room.

Tiny by design: no images, no Three.js, no heavy frameworks. Just Canvas2D shapes (< 50KB total) so the Pi 3 GPU stays happy at 60fps.

## What it does

- Sprite character with states: `idle`, `run`, `sit`, `tap`, `celebrate`, `talk`
- Room-aware physics: walks only on walkable surfaces, avoids obstacles, sits on sittable surfaces
- Camera warp correction: uses homography from `calibration` module so angled projector looks straight
- Playful lamp tap: bounce + sparkle particles, then fires `onLampOn` callback (abstract — hook real smart plug there)
- Simple API: `spawn_sprite()`, `move_to(target)`, `tap()`, `sit_on(surface)`

## Run locally (dev)

```bash
cd sprite_projector
python3 -m http.server 8000
# open http://localhost:8000
```

On Pi:
```bash
chromium-browser --kiosk --noerrdialogs --disable-infobars http://localhost:8000
```

Or via Flask wrapper:
```bash
pip install flask flask-cors
python3 server.py
```

## Room Model (no hardcoding)

Passed from `room_understanding` module. Example:

```json
{
  "bounds": {"x":0, "y":0, "w":1, "h":1},
  "walkable": [
    {"id":"floor","type":"floor","x":0.05,"y":0.7,"w":0.9,"h":0.25},
    {"id":"bed","type":"bed","x":0.02,"y":0.45,"w":0.32,"h":0.22},
    {"id":"couch","type":"couch","x":0.68,"y":0.52,"w":0.28,"h":0.2}
  ],
  "sittable": [
    {"id":"bed_edge","type":"bed","x":0.08,"y":0.62,"w":0.2,"h":0.08,"sit_y":0.58},
    {"id":"couch_arm","type":"couch","x":0.72,"y":0.6,"w":0.18,"h":0.06,"sit_y":0.54}
  ],
  "obstacles": [
    {"id":"wall_edge","x":0,"y":0,"w":1,"h":0.05}
  ],
  "interactives": [
    {"id":"lamp","type":"lamp","x":0.45,"y":0.32,"w":0.08,"h":0.18,"tap_x":0.49,"tap_y":0.41}
  ]
}
```

All coords are normalized 0-1 in **camera space**. Warp module maps them to projector pixels.

If room model not loaded, we fallback to `floor = bottom 25%`.

## Warp / Projection Mapping

From calibration module (camera sees projection):

```json
{
  "homography": [[h11,h12,h13],[h21,h22,h23],[h31,h32,h33]],
  "projector_corners_camera": [[x0,y0],[x1,y1],[x2,y2],[x3,y3]],
  "valid": true
}
```

`warp.js` applies homography to every logical point → projector pixel. Handles cheap projectors not square to wall. No hardcode.

## API (JS)

```js
// room + warp setup
SpriteOS.setRoomModel(roomJson)
SpriteOS.setWarpMatrix(homography) // 3x3 or null for identity

// lifecycle
SpriteOS.spawn_sprite({x:0.1, y:0.8, scale:1})

// all return promises
await SpriteOS.move_to({x:0.5, y:0.8})
await SpriteOS.move_to({id:"lamp"}) // looks up interactives
await SpriteOS.tap("lamp", {
  onLampOn: () => fetch('/api/lamp/on',{method:'POST'}),
  sparkle: true
})
await SpriteOS.sit_on("bed_edge")
SpriteOS.say("hi!", 2000) // talk state

SpriteOS.setState("celebrate")
```

Python side (from Pi system) can POST to the Flask server to trigger same actions.

## Architecture

```
index.html  -> fullscreen black canvas, hides cursor
style.css   -> minimal, Pi 3 friendly (no filters, no backdrop-filter)
warp.js     -> homography math, pointTransform()
room.js     -> Walkable / sittable / obstacle logic, path clamp
sprite.js   -> Sprite class + state machine + particle sparkles
app.js      -> wiring, API, demo loop + keyboard debug (for dev)
server.py   -> optional Flask wrapper that serves files + API
```

Designed to be reusable:
- No lamp position hardcoded
- No 11x11 room size hardcoded
- No Pi-only code — works in any browser, but optimized for Pi 3

## Pi 3 perf notes

- Canvas 720p max, we downscale if >1280x720
- No images; sprite is vector-drawn (6 circles + 2 lines)
- Particles capped at 40, reuses objects
- RequestAnimationFrame only when visible
- Chrome flags: disable vsync thrashing, use `--disable-gpu-vsync` if tearing

## Hooking real lamp

```js
SpriteOS.on('lamp_tap', async (target) => {
  // replace with your smart plug driver
  await fetch('/api/plug/on', {method:'POST', body: JSON.stringify({id: target.id})})
})
```

`server.py` shows abstract callback version — it doesn't care which plug lib you use.
