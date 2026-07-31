# Lamp Discovery — Reusable Core

Auto-discovers which lamp in a room is yours (the one on your smart plug) and where it is for projection targeting.

Built for **Pi 3 + Pi Camera Module v2 + cheap projector** but designed to be reusable when we evolve the projector mapping / room understanding.

## What it does

1. **Detects lamp candidates** in a single camera frame
2. **Controls a smart plug** via an abstract interface (no hardcoded brand)
3. **Blink-tests** each candidate: toggles plug → measures luminance change in that region → identifies the controllable lamp
4. **Returns** lamp boxes + which is yours + precise tap point for Sprite animation

## Design for reusability

- No hardcoded plug brand — implement `SmartPlugController`
- No hardcoded camera — implement `Camera` or pass `numpy` images directly
- Detection is pluggable: tries `YOLOv8n` → `MobileNet-SSD (OpenCV DNN)` → pure OpenCV heuristic
- Works on Pi 3 CPU, but will auto-upgrade if you give it a better model
- All outputs are serializable dataclasses so calibration / projection mapping can consume them

## Folder layout

```
lamp_discovery/
  lamp_discovery/
    types.py          # BoundingBox, LampCandidate, DiscoveryResult
    detector.py       # LampDetector (YOLO / SSD / heuristic fallback)
    plug_controller.py# Abstract controller + Mock + stubs for Kasa/Tuya/Shelly
    camera.py         # Abstract camera + PiCamera module
    identifier.py     # BlinkIdentifier — luminance-change logic
    discovery.py      # Orchestrator: detect → blink → choose
  examples/
    example_mock.py   # Runs without hardware
    example_pi.py     # Pi 3 + Pi Camera example
  requirements.txt
```

## Quick API

```python
from lamp_discovery import LampDiscovery, MockPlugController, MockCamera
from lamp_discovery.detector import LampDetector
from lamp_discovery.identifier import BlinkIdentifier

# Plug in your own controller later
plug = MockPlugController()  # or TPLinkKasaController("192.168.1.42")

discovery = LampDiscovery(
    detector=LampDetector(model="auto"),  # auto = yolo -> ssd -> heuristic
    plug=plug,
    identifier=BlinkIdentifier(settle_ms=800, diff_threshold=12.0)
)

# Option A: pass an image you already captured
import cv2
frame = cv2.imread("room.jpg")
result = discovery.discover(frame)

# Option B: let it capture from a camera abstraction
# result = discovery.discover_from_camera(camera)

print(result.target)  # LampCandidate for YOUR lamp
print(result.target.tap_point)  # (x,y) in image coords for animation
print(result.all_candidates)
```

### Output

`DiscoveryResult`:
- `all_candidates: List[LampCandidate]` — every lamp-like object found
- `target: Optional[LampCandidate]` — the one that blinked with the plug
- `target_index: int` — index in all_candidates
- `confidences: List[float]` — blink evidence scores
- `debug_frames: dict` — optional before/after crops for UI/debug

`LampCandidate`:
- `bbox: BoundingBox` (x, y, w, h, in pixels)
- `score: float` — detector confidence
- `tap_point: (x,y)` — center-bottom biased for animation targeting
- `center: (x,y)`
- `mean_luminance: float`

## Blink test logic

For each candidate bbox (with 15% padding):
1. Capture baseline → `mean(luminance)` in ROI
2. `plug.turn_off()` → wait `settle_ms`
3. Capture off → measure again
4. `plug.turn_on()` → wait `settle_ms`
5. Capture on → diff = |on - off| + |on - baseline|

Diff > threshold → candidate is the controllable lamp. Highest diff wins if multiple.

The threshold is configurable; room daylight is handled by waiting for settle and using LAB L-channel.

## Adding a real plug brand

```python
from lamp_discovery.plug_controller import SmartPlugController

class MyKasaController(SmartPlugController):
    def __init__(self, ip): ...
    def is_on(self) -> bool: ...
    def turn_on(self) -> None: ...
    def turn_off(self) -> None: ...
```

Then pass it to `LampDiscovery(plug=MyKasaController(...))`.

Stubs for Kasa, Tapo, Tuya, Shelly are in `plug_controller.py` — fill in the API call.

## On Pi 3 performance

- **Heuristic mode** (~0.2-0.6s/frame): pure OpenCV, works reliably for your 11x11 room with 1 lamp on bedstand
- **MobileNet-SSD** (~1-2s): if you download the Caffe model, set `model="ssd"`
- **YOLOv8n** (~3-6s on Pi 3): if you `pip install ultralytics`, set `model="yolo"` — fine for calibration, not real-time

Calibration only runs once at startup / on-demand, so Pi 3 speed is okay.

## Integration with projection mapping

Feed `result.target.tap_point` and `bbox` into your projection mapper:

```python
# image (camera) -> projector coords
projector_xy = homography.map(result.target.tap_point)
sprite.run_to(projector_xy)
```

Also expose `all_candidates` to UI so a child can tap a lamp if auto-fail.

## Next evolve

- Add depth / bed / couch segmentation and pass as `context_objects`
- Use multiple frames to reject reflections
- Time-of-flight lamp pairing (color temp change)
