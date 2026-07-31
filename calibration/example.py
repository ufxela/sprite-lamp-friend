"""
Example usage on Pi 3 + Pi Camera Module v2 + cheap Amazon projector opposite lamp wall.

Run on Pi:
    export DISPLAY=:0
    python example.py --backend auto

Run on laptop (no hardware):
    python example.py --backend null --debug

What it does:
- Loads or runs calibration
- Shows how animation would use warp_image
- Shows how room-understanding would use warp_point camera_to_projector
"""
import argparse
import numpy as np

from config import CalibrationConfig
from camera import create_camera
from projector import create_projector
from calibrator import ProjectorCameraCalibrator
import patterns


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", default="auto", choices=["auto", "pygame", "web", "null"])
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    cfg = CalibrationConfig(
        projector_width=1280,
        projector_height=720,
        camera_width=1280,
        camera_height=720,
        debug=args.debug
    )

    cam = create_camera(cfg)
    proj = create_projector(cfg, backend=args.backend)
    calib = ProjectorCameraCalibrator(cam, proj, cfg)

    print("[example] loading cache or calibrating...")
    if not calib.load_cache():
        ok = calib.calibrate()
        print(f"calibrate() -> {ok}")
    else:
        print("loaded from cache")

    print("warp_matrix (wall->proj):")
    print(calib.get_warp_matrix())
    print("proj->cam:")
    print(calib.get_projector_to_camera_matrix())

    # Example: animation module - draw in wall 0-1 space
    # For this room 11x11 ft, bed left, couch right, lamp on bedstand:
    # animation wants to run along "floor" line at v=0.8 and tap lamp at (0.5, 0.3)
    wall_frame = np.zeros((cfg.projector_height, cfg.projector_width, 3), dtype=np.uint8)
    # draw fake floor line
    try:
        import cv2
        cv2.line(wall_frame, (0, int(cfg.projector_height*0.8)), (cfg.projector_width, int(cfg.projector_height*0.8)), (255,255,255), 2)
        cv2.circle(wall_frame, (int(cfg.projector_width*0.5), int(cfg.projector_height*0.3)), 10, (0,255,0), -1)
    except ImportError:
        pass

    warped = calib.warp_image(wall_frame, direction="wall_to_projector")
    print(f"[example] warped wall frame {wall_frame.shape} -> {warped.shape} for projector")

    # Show it
    proj.display(warped, hold_ms=2000)

    # Example: room-understanding - camera sees lamp at camera px 600,400, where should Sprite go in projector px?
    x_cam, y_cam = 600, 400
    x_proj, y_proj = calib.warp_point(x_cam, y_cam, direction="camera_to_projector")
    print(f"Camera lamp at ({x_cam},{y_cam}) -> Projector ({x_proj:.1f},{y_proj:.1f})")

    # Also wall UV
    u, v = 0.5, 0.3
    x_p2, y_p2 = calib.warp_point(u, v, direction="wall_to_projector")
    print(f"Wall UV ({u},{v}) -> Projector ({x_p2:.1f},{y_p2:.1f})")

    proj.close()
    cam.close()


if __name__ == "__main__":
    main()
