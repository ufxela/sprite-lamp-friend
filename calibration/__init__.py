"""
projected-sprite-lamp-friend / calibration
Reusable projector-camera calibration for Pi 3.

Import:

    from calibration import ProjectorCameraCalibrator, create_camera, create_projector, CalibrationConfig

    cfg = CalibrationConfig(projector_width=1280, projector_height=720)
    cam = create_camera(cfg)
    proj = create_projector(cfg, backend="auto")  # pygame or web or null
    calib = ProjectorCameraCalibrator(cam, proj, cfg)

    if not calib.load_cache():
        calib.calibrate()

    # API requested:
    H = calib.get_warp_matrix()
    cam_to_proj = calib.get_camera_to_projector_matrix()
    proj_to_cam = calib.get_projector_to_camera_matrix()

    x_c, y_c = calib.warp_point(x_p, y_p, direction='projector_to_camera')
    x_p, y_p = calib.warp_point(x_c, y_c, direction='camera_to_projector')
    x_p, y_p = calib.warp_point(u, v, direction='wall_to_projector')  # u,v 0-1 normalized wall

    warped = calib.warp_image(sprite_frame, direction='wall_to_projector')

Separation:
- camera.py : Pi Camera Module v2 -> BGR frames, falls back to USB webcam
- projector.py : pygame fullscreen -> displays patterns, keeps wall black otherwise
- patterns.py + homography.py : pure OpenCV math, no IO
- calibrator.py : orchestrates, caches to .npz

For 11x11 room with bed left, couch right, lamp on bedstand against wall:
- projector + camera opposite wall -> strong keystone possible
- quad detection uses white-black diff to ignore ambient
- cheap Amazon projector overscan cropped via wall_rect_padding 0.05

Next modules can reuse:
    from calibration import calibrator_instance  # share singleton, or load_cache()

Lamp auto-discovery uses same cam/proj:
    cam.capture() while toggling smart plug, diff illumination to find target lamp
"""
from .config import CalibrationConfig
from .camera import create_camera, CameraBase
from .projector import create_projector, ProjectorBase
from .calibrator import ProjectorCameraCalibrator

__all__ = [
    "CalibrationConfig",
    "create_camera", "CameraBase",
    "create_projector", "ProjectorBase",
    "ProjectorCameraCalibrator"
]
