"""
Pi Camera abstraction that works on Pi 3 + Pi Camera Module v2
and falls back to USB webcam / synthetic image for dev.

Why this matters for reusability:
- animation and room-understanding both need camera frames
- Pi 3 is slow, so capture is low-res by default
- picamera2 is new Raspbian, picamera is legacy, cv2 is fallback

Usage:
    cam = Camera(config)
    frame = cam.capture()  # BGR numpy array
    cam.close()
"""
import time
import numpy as np
from typing import Optional

from .config import CalibrationConfig

try:
    import cv2
except ImportError:
    cv2 = None


class CameraBase:
    def capture(self) -> np.ndarray:
        raise NotImplementedError

    def close(self):
        pass


class PiCamera2Wrapper(CameraBase):
    """Preferred for Raspbian Bookworm+ on Pi 3."""
    def __init__(self, cfg: CalibrationConfig):
        from picamera2 import Picamera2
        self.cfg = cfg
        self.picam2 = Picamera2()
        config = self.picam2.create_still_configuration(
            main={"size": (cfg.camera_width, cfg.camera_height)},
            buffer_count=2
        )
        self.picam2.configure(config)
        self.picam2.start()
        time.sleep(1.0)  # warmup for auto exposure on v2 module

    def capture(self) -> np.ndarray:
        # picamera2 returns RGB, convert to BGR for OpenCV compatibility
        arr = self.picam2.capture_array()
        if arr.ndim == 3 and arr.shape[2] == 4:  # RGBA
            arr = arr[:, :, :3]
        # RGB -> BGR
        if arr.ndim == 3:
            arr = arr[:, :, ::-1].copy()
        if self.cfg.camera_rotation == 90:
            arr = np.rot90(arr, k=1)
        elif self.cfg.camera_rotation == 180:
            arr = np.rot90(arr, k=2)
        elif self.cfg.camera_rotation == 270:
            arr = np.rot90(arr, k=3)
        return arr

    def close(self):
        try:
            self.picam2.stop()
            self.picam2.close()
        except Exception:
            pass


class PiCameraLegacyWrapper(CameraBase):
    def __init__(self, cfg: CalibrationConfig):
        import picamera
        import picamera.array
        self.cfg = cfg
        self.camera = picamera.PiCamera()
        self.camera.resolution = (cfg.camera_width, cfg.camera_height)
        self.camera.rotation = cfg.camera_rotation
        time.sleep(1)
        self._pi_rgb = picamera.array.PiRGBArray(self.camera)

    def capture(self) -> np.ndarray:
        self._pi_rgb.truncate(0)
        self.camera.capture(self._pi_rgb, format='bgr')
        return self._pi_rgb.array.copy()

    def close(self):
        try:
            self.camera.close()
        except Exception:
            pass


class UsbCameraWrapper(CameraBase):
    """Fallback for dev without Pi Camera."""
    def __init__(self, cfg: CalibrationConfig):
        if cv2 is None:
            raise RuntimeError("OpenCV required for USB camera fallback")
        self.cfg = cfg
        self.cap = cv2.VideoCapture(0)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.camera_width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.camera_height)
        if not self.cap.isOpened():
            raise RuntimeError("Could not open /dev/video0")

    def capture(self) -> np.ndarray:
        ret, frame = self.cap.read()
        if not ret:
            raise RuntimeError("Camera capture failed")
        return frame

    def close(self):
        self.cap.release()


class FakeCamera(CameraBase):
    """Synthetic camera for testing on laptop without hardware."""
    def __init__(self, cfg: CalibrationConfig):
        self.cfg = cfg
        self.counter = 0

    def capture(self) -> np.ndarray:
        # Return black with some noise; user will replace with real test logic
        h, w = self.cfg.camera_height, self.cfg.camera_width
        img = np.zeros((h, w, 3), dtype=np.uint8)
        # draw fake quad for debug
        if self.counter == 0:
            pass
        self.counter += 1
        return img


def create_camera(cfg: CalibrationConfig) -> CameraBase:
    last_err = None
    if cfg.use_picamera2:
        try:
            return PiCamera2Wrapper(cfg)
        except Exception as e:
            last_err = e
    try:
        return PiCameraLegacyWrapper(cfg)
    except Exception as e:
        last_err = e
    try:
        return UsbCameraWrapper(cfg)
    except Exception as e:
        last_err = e
    if cfg.debug:
        print(f"[camera] Using FakeCamera (no hardware). Last error: {last_err}")
    return FakeCamera(cfg)
