# Projector-Camera Calibration — Pi 3 + Pi Camera v2 + Cheap Projector

Reusable core for `projected-sprite-lamp-friend`. Handles the ugly reality: projector opposite wall in 11x11 room, not square, keystoned, lamp on bedstand between bed left / couch right.

## Problem
Cheap Amazon projector placed opposite lamp wall is never square. Animation running straight looks diagonal/ warped. Also need to know: where can Sprite walk? Where does camera see projector bounds? Where is lamp in projector coords?

## Solution: camera feedback loop
1. Display black, capture baseline (ambient)
2. Display white, capture, diff -> finds projector illumination quad in camera
3. Compute homographies:
   - `H_proj->cam` (4 corners of projector frame to quad in camera)
   - `H_cam->proj` = inverse
   - `H_wall->proj` = normalized wall 0-1 to inset projector rect (fixes overscan)
   - `H_proj->wall` = inverse

Cache saved to `calibration_cache.npz` so Pi 3 doesn't recalibrate every boot. Re-calibrate if projector moves.

## Light deps for Pi 3
- `opencv-python-headless` (apt: `python3-opencv` preferred)
- `numpy`
- `pygame` for fullscreen (no browser)
- `picamera2` for Pi Camera Module v2 (fallback to picamera, then USB, then FakeCamera for dev)

Install on Raspbian:
```bash
sudo apt update
sudo apt install -y python3-picamera2 python3-opencv python3-pygame
pip3 install numpy -i https://www.piwheels.org/simple
```

## API (what you asked for)

```python
from calibration import CalibrationConfig, create_camera, create_projector, ProjectorCameraCalibrator

cfg = CalibrationConfig()
cam = create_camera(cfg)
proj = create_projector(cfg, backend="auto")
calib = ProjectorCameraCalibrator(cam, proj, cfg)

if not calib.load_cache():
    calib.calibrate()  # flashes white/black, 2 sec

H_warp = calib.get_warp_matrix()                   # wall->proj pre-warp
H_c2p = calib.get_camera_to_projector_matrix()
H_p2c = calib.get_projector_to_camera_matrix()

x_c, y_c = calib.warp_point(x_p, y_p, "projector_to_camera")
x_p, y_p = calib.warp_point(x_c, y_c, "camera_to_projector")
x_p, y_p = calib.warp_point(u, v, "wall_to_projector")  # u,v 0-1

warped = calib.warp_image(sprite_frame, "wall_to_projector")
```

## How other modules reuse

**Animation:**
```python
frame_wall = draw_sprite_at(u,v)  # 0-1 wall space, floor at 0.8, lamp at 0.5,0.3
frame_proj = calib.warp_image(frame_wall, "wall_to_projector")
proj.display(frame_proj)
```
No keystone - Sprite stays in bounds even when projector skewed.

**Room understanding:**
```python
# lamp detector gives (x_cam, y_cam) from camera frame
x_proj, y_proj = calib.warp_point(x_cam, y_cam, "camera_to_projector")
# now animation can run_to_lamp at that projector coordinate
```

**Lamp auto-discovery (next module):**
Uses same `cam` and `proj`, toggles smart plug, diffs brightness in quad to identify target.

## Files
- `config.py` - tunable for different cheap projectors
- `camera.py` - PiCamera2 wrapper, warmup handling for v2 module
- `projector.py` - pygame fullscreen, web fallback, null for CI
- `patterns.py` - white/black/four-corners, quad detection via diff+threshold+contour
- `homography.py` - pure math, no IO
- `calibrator.py` - public API, caching, median of N frames for Pi 3 noise
- `__init__.py` - clean imports
- `example.py` - runnable demo

## Reusability / change-proofing
- No hardcoded resolution: config drives everything
- No ML dependency: classic CV works on Pi 3 CPU
- Backends pluggable: replace pygame with browser/web artifact later
- FakeCamera lets CI test without Pi hardware
- Matrices copied on return, cache versioned, debug flag isolated

## 11x11 room specifics
- opposite wall = projector beam crosses room, sees bed left, couch right, bedstand lamp center-ish
- white-black diff ignores bed/couch clutter, focuses on bright projected rectangle
- inset `wall_rect_padding=0.05` crops cheap projector overscan
- camera at 1280x720 not full 3280x2464 to stay >=15fps on Pi 3

## Next
- Room understanding module will call `get_projector_bounds_in_camera()` to mask detection to just wall.
- Animation module will use `warp_image` each frame (pre-compute H once, fast `cv2.warpPerspective` per frame).
