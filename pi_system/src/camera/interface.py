"""
Camera interface - Pi Camera Module v2 + OpenCV fallback
Pi 3 friendly: uses libcamera via picamera2, downscales to save CPU
"""
from typing import Optional, Tuple
import numpy as np

class Camera:
    def __init__(self, cfg):
        self.cfg = cfg
        self.width, self.height = cfg.camera_resolution if hasattr(cfg, "camera_resolution") else (1640,1232)
        # downscale for processing
        self.proc_w, self.proc_h = 640, 480
        self._impl = None
        self._use = cfg.module if hasattr(cfg, "module") else "picamera2"

    def start(self):
        if self._use == "picamera2":
            try:
                from picamera2 import Picamera2
                self._impl = Picamera2()
                config = self._impl.create_preview_configuration(
                    main={"size": (self.width, self.height)},
                    lores={"size": (self.proc_w, self.proc_h)}
                )
                self._impl.configure(config)
                self._impl.start()
                print("[Camera] picamera2 started")
                return
            except Exception as e:
                print(f"[Camera] picamera2 failed: {e}, falling back to cv2")
        # fallback
        import cv2
        self._impl = cv2.VideoCapture(0)
        self._use = "opencv"
    
    def capture(self) -> np.ndarray:
        """Returns BGR image at proc resolution"""
        if self._use == "picamera2":
            # lores stream is faster
            frame = self._impl.capture_array("lores")
            # picamera2 returns RGB, convert to BGR for OpenCV
            if len(frame.shape)==3:
                import cv2
                return cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            return frame
        else:
            import cv2
            ret, frame = self._impl.read()
            if not ret: return None
            return cv2.resize(frame, (self.proc_w, self.proc_h))
    
    def capture_highres(self) -> np.ndarray:
        if self._use == "picamera2":
            return self._impl.capture_array("main")
        return self.capture()
    
    def stop(self):
        if self._impl and hasattr(self._impl, "stop"):
            self._impl.stop()

def get_camera(cfg): return Camera(cfg)
