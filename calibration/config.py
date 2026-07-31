"""
Calibration config - keeps Pi 3 constraints in mind.
"""
from dataclasses import dataclass, field
from typing import Tuple

@dataclass
class CalibrationConfig:
    # Projector resolution - cheap Amazon projector is often 1280x720 or 1920x1080
    projector_width: int = 1280
    projector_height: int = 720

    # Camera resolution - Pi Camera v2 is 3280x2464, but we use 1280x720 for speed on Pi 3
    camera_width: int = 1280
    camera_height: int = 720

    # Pattern settings
    pattern_white_threshold: int = 200  # for detecting white pattern vs black
    blur_kernel: int = 5
    min_contour_area: int = 1000

    # Homography RANSAC threshold
    ransac_thresh: float = 5.0

    # Where to save calibration
    cache_file: str = "calibration_cache.npz"

    # For Pi Camera Module v2 specifically
    camera_rotation: int = 0  # 0, 90, 180, 270
    use_picamera2: bool = True  # try picamera2 first, fall back

    # Detection
    num_calibration_frames: int = 3  # average N frames to reduce noise on Pi 3
    exposure_delay_ms: int = 500  # wait after projecting before capture

    # Target wall rect - normalized wall coords 0-1, will be mapped to projector
    wall_rect_padding: float = 0.05

    debug: bool = False
