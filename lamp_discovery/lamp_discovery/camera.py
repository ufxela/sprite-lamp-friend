"""
Camera abstraction for Pi Camera Module v2 + mocks.
"""
from abc import ABC, abstractmethod
from typing import Optional
import numpy as np

class Camera(ABC):
    @abstractmethod
    def capture(self) -> np.ndarray:
        """Return BGR image (H,W,3) uint8"""
        ...

    def close(self): pass


class MockCamera(Camera):
    """Generates a synthetic room for testing without hardware."""
    def __init__(self, idx_target: int = 0, with_noise: bool = True):
        self.frames = 0
        self.idx_target = idx_target
        self.with_noise = with_noise
        self._plug_on = True  # set externally by test harness to simulate lamp brightness

    def set_plug_state(self, on: bool):
        self._plug_on = on

    def capture(self) -> np.ndarray:
        # 640x480 fake room: 3 lamp blobs, center one brightens when plug_on
        import cv2
        h, w = 480, 640
        img = np.full((h,w,3), 40, dtype=np.uint8)  # dark room
        # bed left (large rectangle)
        cv2.rectangle(img, (10, 300), (200, 470), (30,30,60), -1)
        # couch right
        cv2.rectangle(img, (450, 280), (630, 460), (50,45,35), -1)
        # bedstand + lamps
        lamp_positions = [(300, 120, 60, 100), (100, 180, 50, 80), (520, 140, 55, 90)]
        for i, (x,y,ww,hh) in enumerate(lamp_positions):
            bright = 220 if (i == self.idx_target and self._plug_on) else 90
            # lampshade
            cv2.ellipse(img, (x+ww//2, y+hh//3), (ww//2, hh//3), 0, 0, 360, (bright, bright, bright-20), -1)
            # glow if on
            if i == self.idx_target and self._plug_on:
                cv2.circle(img, (x+ww//2, y+hh//3), ww, (90,90,120), -1)
                img = cv2.addWeighted(img, 0.9, np.full_like(img, 20), 0.1, 0)
        self.frames += 1
        if self.with_noise:
            noise = np.random.randint(0, 10, img.shape, dtype=np.uint8)
            img = cv2.add(img, noise)
        return img


class PiCameraModuleV2(Camera):
    """Real Pi Camera via picamera2 (preferred) or legacy picamera."""
    def __init__(self, resolution=(640,480)):
        self.resolution = resolution
        self._picam2 = None
        self._legacy = None
        try:
            from picamera2 import Picamera2  # Bookworm / Bullseye
            self._picam2 = Picamera2()
            cfg = self._picam2.create_still_configuration(main={"size": resolution})
            self._picam2.configure(cfg)
            self._picam2.start()
        except ImportError:
            try:
                import picamera
                import io
                self._legacy = picamera.PiCamera(resolution=resolution)
                self._legacy.start_preview()
                import time; time.sleep(2)
            except ImportError:
                raise RuntimeError("No Pi camera library found. Install picamera2 or use MockCamera.")

    def capture(self) -> np.ndarray:
        if self._picam2:
            arr = self._picam2.capture_array()
            # picamera2 gives RGB, convert to BGR for OpenCV
            import cv2
            if arr.shape[2] == 4:
                arr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
            else:
                arr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            return arr
        else:
            import io, numpy as np
            from PIL import Image
            stream = io.BytesIO()
            self._legacy.capture(stream, format='jpeg')
            stream.seek(0)
            img = Image.open(stream)
            return np.array(img)[:,:,::-1].copy()

    def close(self):
        if self._picam2:
            self._picam2.stop()
