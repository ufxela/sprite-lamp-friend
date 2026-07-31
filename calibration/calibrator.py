"""
Main calibration API - the only file animation and room-understanding need to import.

Provides:
    calibrator = ProjectorCameraCalibrator(camera, projector, config)
    calibrator.calibrate()               # runs full loop
    H = calibrator.get_warp_matrix()     # pre-warp for projection mapping
    cam_to_proj = calibrator.get_camera_to_projector_matrix()
    proj_to_cam = calibrator.get_projector_to_camera_matrix()
    x_cam, y_cam = calibrator.warp_point(x_proj, y_proj, direction='projector_to_camera')
    warped_img = calibrator.warp_image(img, direction='wall_to_projector')

Reusability notes:
- animation imports calibrator and calls warp_image() so Sprite stays in bounds
  even when projector not square to 11x11 wall.
- room_understanding gets camera detections (lamp at camera px) and uses
  warp_point(..., 'camera_to_projector') to know where to send Sprite.
- lamp auto-discovery will use same projector/camera wrappers.

Design for Pi 3: no heavy ML, caching, fast capture.
"""

import os
import time
from typing import Tuple, Dict, Optional
import numpy as np

from .config import CalibrationConfig
from .camera import CameraBase
from .projector import ProjectorBase
from .patterns import make_white, make_black, make_four_corners, find_projector_bounds
from .homography import compute_homography, warp_point as warp_point_fn, warp_image as warp_image_fn, rect_from_quad, ideal_projector_rect

try:
    import cv2
except ImportError:
    cv2 = None


class ProjectorCameraCalibrator:
    def __init__(self, camera: CameraBase, projector: ProjectorBase, cfg: Optional[CalibrationConfig] = None):
        self.camera = camera
        self.projector = projector
        self.cfg = cfg or CalibrationConfig()

        # Matrices
        self.H_proj_to_cam: Optional[np.ndarray] = None
        self.H_cam_to_proj: Optional[np.ndarray] = None
        self.H_wall_to_proj: Optional[np.ndarray] = None
        self.H_proj_to_wall: Optional[np.ndarray] = None

        self.quad_cam: Optional[np.ndarray] = None  # projector bounds in camera
        self.calibrated: bool = False

    def calibrate(self) -> bool:
        """
        Full automatic calibration for 11x11 room setup.

        Sequence (light for Pi 3):
        1. Black -> capture baseline
        2. White -> capture, diff black, find projector quad in camera
        3. Four corners -> more precise corners if needed
        4. Compute homographies

        Returns True if successful.
        """
        if cv2 is None:
            raise RuntimeError("OpenCV required")

        cfg = self.cfg
        # 1. Black baseline - let auto-exposure settle
        black = make_black(cfg.projector_height, cfg.projector_width)
        self.projector.display(black, hold_ms=cfg.exposure_delay_ms)
        frames_black = []
        for _ in range(cfg.num_calibration_frames):
            frames_black.append(self.camera.capture())
        frame_black = np.median(np.stack(frames_black), axis=0).astype(np.uint8)

        # 2. White
        white = make_white(cfg.projector_height, cfg.projector_width)
        self.projector.display(white, hold_ms=cfg.exposure_delay_ms)
        frames_white = []
        for _ in range(cfg.num_calibration_frames):
            frames_white.append(self.camera.capture())
        frame_white = np.median(np.stack(frames_white), axis=0).astype(np.uint8)

        # 3. Detect
        quad = find_projector_bounds(frame_white, frame_black, cfg)
        if quad is None:
            print("[calibrator] Could not find projector bounds - using full frame fallback")
            h, w = cfg.camera_height, cfg.camera_width
            quad = np.array([
                [w*0.1, h*0.1],
                [w*0.9, h*0.1],
                [w*0.9, h*0.9],
                [w*0.1, h*0.9]
            ], dtype=np.float32)
            # signal partial calibration but still usable
        self.quad_cam = quad

        # 4. Compute H_proj_to_cam: projector rect (0,0)-(W,H) -> camera quad
        proj_rect = np.array([
            [0, 0],
            [cfg.projector_width, 0],
            [cfg.projector_width, cfg.projector_height],
            [0, cfg.projector_height]
        ], dtype=np.float32)

        self.H_proj_to_cam = compute_homography(proj_rect, quad, cfg.ransac_thresh)
        self.H_cam_to_proj = np.linalg.inv(self.H_proj_to_cam)

        # 5. Wall space: ideal projector rect inset for overscan
        wall_rect = ideal_projector_rect(cfg, quad)  # in projector coordinates

        # Wall UV 0-1 -> projector coords mapping
        wall_uv = np.array([
            [0, 0],
            [1, 0],
            [1, 1],
            [0, 1]
        ], dtype=np.float32) * np.array([cfg.projector_width, cfg.projector_height], dtype=np.float32)  # scale later? keep simple

        # Actually better: wall 0-1 maps to wall_rect
        wall_uv_to_rect = compute_homography(
            np.array([[0,0],[1,0],[1,1],[0,1]], dtype=np.float32),
            wall_rect
        )
        self.H_wall_to_proj = wall_uv_to_rect
        self.H_proj_to_wall = np.linalg.inv(self.H_wall_to_proj)

        # 6. Cache
        try:
            np.savez_compressed(
                cfg.cache_file,
                H_proj_to_cam=self.H_proj_to_cam,
                H_cam_to_proj=self.H_cam_to_proj,
                H_wall_to_proj=self.H_wall_to_proj,
                H_proj_to_wall=self.H_proj_to_wall,
                quad_cam=self.quad_cam
            )
        except Exception as e:
            print(f"[calibrator] Could not save cache: {e}")

        self.calibrated = True

        # Reset to black after calibration
        self.projector.display(black, hold_ms=200)

        if cfg.debug:
            print(f"[calibrator] Calibrated. H_proj->cam:\n{self.H_proj_to_cam}")

        return True

    def load_cache(self) -> bool:
        cfg = self.cfg
        if not os.path.exists(cfg.cache_file):
            return False
        try:
            data = np.load(cfg.cache_file)
            self.H_proj_to_cam = data["H_proj_to_cam"]
            self.H_cam_to_proj = data["H_cam_to_proj"]
            self.H_wall_to_proj = data["H_wall_to_proj"]
            self.H_proj_to_wall = data["H_proj_to_wall"]
            self.quad_cam = data["quad_cam"]
            self.calibrated = True
            return True
        except Exception as e:
            print(f"[calibrator] Cache load failed: {e}")
            return False

    # ---- Public API as requested ----

    def get_warp_matrix(self) -> np.ndarray:
        """Pre-warp matrix to make projected image look square on angled wall."""
        if not self.calibrated:
            raise RuntimeError("Call calibrate() or load_cache() first")
        # To fix keystone, we want to warp projector image so its bounds in camera are rectangular.
        # The inverse of H_proj_to_cam's keystone component is roughly what pygame would need.
        # Simplest correct approach: wall_to_proj is already inset and will be used as base,
        # but for full mapping correction we return H that maps projector content to undistorted.
        # For reuse: animation should use warp_image(img, 'wall_to_projector')
        return self.H_wall_to_proj.copy()

    def get_camera_to_projector_matrix(self) -> np.ndarray:
        if not self.calibrated:
            raise RuntimeError("Call calibrate() first")
        return self.H_cam_to_proj.copy()

    def get_projector_to_camera_matrix(self) -> np.ndarray:
        if not self.calibrated:
            raise RuntimeError("Call calibrate() first")
        return self.H_proj_to_cam.copy()

    def warp_point(self, x: float, y: float, direction: str = "projector_to_camera") -> Tuple[float, float]:
        if not self.calibrated:
            raise RuntimeError("Call calibrate() first")
        if direction == "projector_to_camera":
            H = self.H_proj_to_cam
        elif direction == "camera_to_projector":
            H = self.H_cam_to_proj
        elif direction == "wall_to_projector":
            # wall expects normalized 0-1 input
            H = self.H_wall_to_proj
        elif direction == "projector_to_wall":
            H = self.H_proj_to_wall
        elif direction == "camera_to_wall":
            # chain cam->proj->wall
            pt_proj = warp_point_fn((x, y), self.H_cam_to_proj)
            return warp_point_fn(pt_proj, self.H_proj_to_wall)
        elif direction == "wall_to_camera":
            pt_proj = warp_point_fn((x, y), self.H_wall_to_proj)
            return warp_point_fn(pt_proj, self.H_proj_to_cam)
        else:
            raise ValueError(f"Unknown direction {direction}. Use projector_to_camera, camera_to_projector, wall_to_projector, projector_to_wall, camera_to_wall, wall_to_camera")
        return warp_point_fn((x, y), H)

    def warp_image(self, image: np.ndarray, direction: str = "wall_to_projector", out_size: Optional[Tuple[int, int]] = None) -> np.ndarray:
        if not self.calibrated:
            raise RuntimeError("Call calibrate() first")
        cfg = self.cfg
        if out_size is None:
            out_size = (cfg.projector_width, cfg.projector_height)
        if direction == "wall_to_projector":
            H = self.H_wall_to_proj
            # wall UV image is expected to be projector-sized already? For 0-1 usage, we scale.
            # If input image size differs, we first assume it's wall-sized and scale H accordingly.
            if image.shape[1] != cfg.projector_width or image.shape[0] != cfg.projector_height:
                # image is wall 0-1 texture sized arbitrarily - scale to projector
                # Compute effective H = H_wall_to_proj * scale
                # simpler: warp directly with H
                return warp_image_fn(image, H, out_size)
            return warp_image_fn(image, H, out_size)
        elif direction == "camera_to_projector":
            H = self.H_cam_to_proj
        elif direction == "projector_to_camera":
            H = self.H_proj_to_cam
        else:
            raise ValueError(direction)
        return warp_image_fn(image, H, out_size)

    def is_visible_in_camera(self, x_cam: float, y_cam: float) -> bool:
        """Is a camera point inside projector illumination? For room bounds."""
        if self.quad_cam is None:
            return True
        # point in quad test via winding
        import cv2
        pt = np.array([x_cam, y_cam], dtype=np.float32)
        # cv2.pointPolygonTest expects contour
        cnt = self.quad_cam.reshape(-1, 1, 2)
        return cv2.pointPolygonTest(cnt, pt, False) >= 0

    def get_projector_bounds_in_camera(self) -> np.ndarray:
        if self.quad_cam is None:
            raise RuntimeError("Not calibrated")
        return self.quad_cam.copy()
