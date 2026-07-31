"""
Projector-Camera calibration + projection mapping

Goal: projector not square to wall -> keystone + bounds.

Pi 3 approach (lightweight, no Gray code needed for v1):
  1. Project white border / chessboard
  2. Camera captures where projector light falls
  3. Find quadrilateral of projection in camera frame
  4. Compute homography H_cam->proj and H_proj->cam
  5. Save to data/calibration/homography.npz

Later: Gray code structured light for dense mapping (if needed).

Reusable interface: Calibration.get_warp_matrix()
Sprite renderer uses it to pre-warp frames so they look square on wall.
And to map camera (x,y) -> projector (x,y).
"""
import numpy as np
import cv2
from pathlib import Path

class ProjectorCameraCalibrator:
    def __init__(self, projector, camera, save_path="data/calibration/homography.npz"):
        self.proj = projector
        self.cam = camera
        self.save_path = Path(save_path)

    def find_projector_quad_in_camera(self, threshold=200) -> np.ndarray:
        """
        Projections: fully white vs black - diff gives projector rectangle.
        Returns 4 corners in camera coords (tl,tr,br,bl)
        """
        import time, cv2
        # black
        self.proj.show_color((0,0,0))
        time.sleep(0.5)
        black = self.cam.capture()
        # white
        self.proj.show_color((255,255,255))
        time.sleep(0.5)
        white = self.cam.capture()

        diff = cv2.absdiff(white, black)
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        _, thresh = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)
        # clean
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT,(5,5))
        thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            raise RuntimeError("No projector light found - check projector on, camera exposure")
        largest = max(contours, key=cv2.contourArea)
        epsilon = 0.02* cv2.arcLength(largest, True)
        quad = cv2.approxPolyDP(largest, epsilon, True)
        if len(quad)!=4:
            # fallback to bounding rect
            x,y,w,h = cv2.boundingRect(largest)
            quad = np.array([[x,y],[x+w,y],[x+w,y+h],[x,y+h]], dtype=np.float32)
        else:
            quad = quad.reshape(4,2).astype(np.float32)
        # order tl,tr,br,bl
        quad = self._order_points(quad)
        return quad

    def _order_points(self, pts):
        rect = np.zeros((4,2), dtype=np.float32)
        s = pts.sum(axis=1)
        rect[0]=pts[np.argmin(s)]  # tl
        rect[2]=pts[np.argmax(s)]  # br
        diff = np.diff(pts, axis=1)
        rect[1]=pts[np.argmin(diff)]  # tr
        rect[3]=pts[np.argmax(diff)]  # bl
        return rect

    def calibrate(self, projector_resolution=(1920,1080)):
        quad_cam = self.find_projector_quad_in_camera()
        h,w = projector_resolution[1], projector_resolution[0]
        quad_proj = np.array([[0,0],[w,0],[w,h],[0,h]], dtype=np.float32)
        H_cam_to_proj = cv2.getPerspectiveTransform(quad_cam, quad_proj)
        H_proj_to_cam = cv2.getPerspectiveTransform(quad_proj, quad_cam)

        self.save_path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(self.save_path, H_cam_to_proj=H_cam_to_proj, H_proj_to_cam=H_proj_to_cam, quad_cam=quad_cam)
        print(f"[Calib] Saved to {self.save_path}")
        print(f"  cam quad: {quad_cam}")
        return H_cam_to_proj, H_proj_to_cam

    def load(self):
        if not self.save_path.exists():
            return None, None
        data = np.load(self.save_path)
        return data["H_cam_to_proj"], data["H_proj_to_cam"]

    def map_camera_to_projector(self, pts_cam, H=None):
        if H is None:
            H,_ = self.load()
        if H is None: return pts_cam
        pts = np.array(pts_cam, dtype=np.float32).reshape(-1,1,2)
        warped = cv2.perspectiveTransform(pts, H)
        return warped.reshape(-1,2)
