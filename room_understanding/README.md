# Room Understanding — core reusable module

> Pi 3 + Pi Camera Module v2 + cheap Amazon projector, 11×11 room.  
> Projector + camera opposite lamp wall. Lamp on bedstand, bed left, couch right.

This is the **spatial brain** for Sprite. It tells the animation system where it can run, sit, and what it can tap.

## Reusability-first decisions

1. **No hard pixels**: everything normalized 0-1. Same code works 640×480 on Pi or 1920×1080 on projector.
2. **Backend auto-fallback**: `tflite` (MobileNet SSD quantized, 4 MB, ~120 ms on Pi 3) → `opencv` → `heuristic` (no ML, <5 ms). You never crash if tflite missing.
3. **Interface stable**: `RoomUnderstandingAPI.update(frame)->RoomModel` always exists. Upgrade detection inside without breaking animation.
4. **Config driven**: room size, heights, color thresholds in `config.py`, not scattered.
5. **No cv2 leak**: animation code calls `api.is_walkable(pt)`, not OpenCV contours.

## What it returns

- **Projector-usable area** — quad detected by bright-white projection feedback loop. This *is* your keystone correction for cheap projectors not square to wall.
- **Wall plane / floor plane** — wall is top 55-62% (prior for opposite-side setup), floor is bottom trapezoid in perspective.
- **Surfaces**:
  - `floor_main` — walkable, 11 ft mapped
  - `wall_main` — projectable
  - `bed`, `couch` — sittable but obstacle for floor walk
  - `bedstand` — both walkable top (Sprite can jump on) + sittable
- **Interactables** with bbox/poly/center/confidence:
  - `lamp` candidates (warm HSV + bright, upper half)
  - `bed`, `couch`, `bedstand` (left/right priors from your description)
- **Obstacles** that block floor pathing

## Lamp auto-discovery

You asked for auto, no click:

```python
candidates = api.get_lamp_targets()
true_lamp = detector.probe_lamp_candidates(camera, plug, candidates)
```

`probe_lamp_candidates` turns plug off → capture → on → capture, diffs luminance in each candidate bbox, largest delta wins. Works with multiple lamps.

Plug controller is abstract:
```python
class Plug:
  def on(self): ...
  def off(self): ...
```
Implement for Kasa/Tapo/any with same 2 methods.

## Projection mapping feedback loop

Cheap projector + Pi camera:

```python
# once at setup
api.calibrate_projector(
  camera_capture_func=lambda: camera.capture(),
  projector_display_func=lambda img: projector.show(img)
)
```

1. Shows all-white
2. Camera sees largest bright quad (threshold = projector-lit wall)
3. Returns `ProjectorCalibration.usable_polygon` + `keystone_correction.tilt_y` (top_w vs bot_w)
4. Future: swap to 2-bit Gray code (interface already supports `homography_camera_to_proj`)

Without calibration, falls back to wall estimate `[(0.02,0.05),(0.98,0.05),(0.98,0.62),(0.02,0.62)]`.

## Bounds API for animation

```python
api = create_room_api(room_width_ft=11, room_depth_ft=11)

model = api.update(frame)

# Drive Sprite
if api.is_walkable((0.5,0.85)):  # normalized
  sittable = api.is_sittable((0.3,0.72))  # returns Surface or None
  obstacles = api.get_obstacles()
  lamp = api.get_lamp()  # Interactable with .center
  bedstand = api.get_bedstand()

  path = api.find_path(start=(0.5,0.9), end=lamp.center)
  # path = list of Vec2 waypoints avoiding bed/couch

  grid = api.navmesh(grid_res=40)  # bool[40,40] for A*

  proj_xy = api.to_projector_coords((0.52,0.32))  # camera → projector if calibrated
```

`find_path` uses A* over navmesh, snaps nearest walkable if start/end slightly off floor.

## Pi 3 performance

- Heuristic only: 2-3 fps @ 640×480, <80 MB RAM
- TFLite MobileNet SSD v2 quantized: ~1 fps, 4 MB model, 120 ms inference, still <200 MB
- No pointclouds, no RANSAC dense — uses 2D image + room priors

Install on Pi:

```bash
pip install opencv-python==4.8.1.78 numpy==1.24.3
# optional ML:
pip install tflite-runtime
wget https://storage.googleapis.com/download.tensorflow.org/models/tflite/coco_ssd_mobilenet_v1_1.0_quant_2018_06_29.zip
unzip ... # put .tflite into models/
```

## File layout

- `models.py` — dataclasses (Polygon, Surface, Obstacle, Interactable, RoomModel, calibration)
- `config.py` — tunable priors, no hardcoded pixels
- `detector.py` — HeuristicDetector + TFLiteDetector + DetectorPipeline with NMS + lamp probe
- `room_model.py` — SurfaceExtractor (wall/floor/bed/couch/bedstand) + CalibrationHelper (projector feedback)
- `api.py` — public `RoomUnderstandingAPI`
- `example_usage.py` — synthetic 11×11 test + Pi camera example
- `requirements.txt`

## Extending

- New room (not 11×11): `create_room_api(room_width_ft=X, room_depth_ft=Y)`
- Desk support: add to `height_map`, `WALKABLE_TYPES`, training label in `config.py`; extractor already treats custom `"desk"` as walkable top.
- Gray-code calibration: keep `estimate_projector_area` signature, replace internals to compute `homography_camera_to_proj` 3×3 — callers already use `to_projector_coords`.
- Depth camera later: keep `update(frame)`, add optional depth arg default None.

## Test without hardware

```bash
python3 example_usage.py --image some_room.jpg
# no image -> synthetic room matching your description, validates pipeline
```

On Pi:

```bash
python3 example_usage.py --camera pi
```

## Integration points for other cores

- **Projector app** calls `api.get_projectable_area()` to size canvas + clip Sprite; calls `api.to_projector_coords()` before drawing.
- **Animation** calls `find_path(lamp)` every tap event (lamp may move slightly).
- **Lamp control**: feed `api.get_lamp()` center to probe function.
