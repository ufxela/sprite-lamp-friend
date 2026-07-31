"""
Projector display - fullscreen canvas

Pi 3 / Raspbian: uses HDMI output, pygame or browser.

Option A (simple, recommended): Flask serves /projection page, Chromium in kiosk opens it fullscreen.
This file wraps that.

show_color, show_image, warp_correction via calibration homography
"""
import cv2, numpy as np
from pathlib import Path

class ProjectorDisplay:
    def __init__(self, cfg, calibrator=None):
        self.cfg = cfg
        res = cfg.projector_resolution if hasattr(cfg,"projector_resolution") else [1920,1080]
        self.w, self.h = res[0], res[1]
        self.calib = calibrator
        self._current = np.zeros((self.h, self.w,3), dtype=np.uint8)
    
    def show_color(self, rgb_tuple):
        import numpy as np
        self._current[:]=rgb_tuple[::-1]  # rgb->bgr for cv
        # if running Flask mode, push via websocket
        self._push()

    def show_image(self, img_bgr, warp=True):
        if warp and self.calib:
            try:
                _, H_proj_to_cam = self.calib.load()
                if H_proj_to_cam is not None:
                    # pre-warp to undo keystone: invert H
                    H,_ = self.calib.load()
                    # warp image by H inverse (approx). For v1 just use H_inv applied to image
                    import cv2
                    # Actually we need to warp *projector image* so camera sees it square
                    # That is inverse: camera quad -> projector quad is H, so we need H_inv
                    H_inv = np.linalg.inv(H)
                    img_bgr = cv2.warpPerspective(img_bgr, H_inv, (self.w, self.h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0,0,0))
            except Exception as e:
                print(f"[Proj] warp failed {e}")
        self._current = img_bgr
        self._push()

    def _push(self):
        # In Flask mode, save to /tmp/current.jpg that web page polls
        try:
            Path("/tmp").mkdir(exist_ok=True)
            cv2.imwrite("/tmp/sprite_current.jpg", self._current)
        except: pass

    def get_frame(self): return self._current
