"""
Calibration patterns and bounds detection.

Cheap projector + Pi Camera v2 opposite wall:
- We flash white/black to get projector region in camera
- Then checkerboard / 4 corners for precise quad

Keep it light for Pi 3: no ML, just OpenCV classic vision.
"""
import cv2
import numpy as np
from typing import List, Tuple, Optional
from .config import CalibrationConfig


def make_white(height: int, width: int) -> np.ndarray:
    return np.ones((height, width, 3), dtype=np.uint8) * 255


def make_black(height: int, width: int) -> np.ndarray:
    return np.zeros((height, width, 3), dtype=np.uint8)


def make_checkerboard(height: int, width: int, squares_x: int = 8, squares_y: int = 6) -> np.ndarray:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    sq_w = width // squares_x
    sq_h = height // squares_y
    for y in range(squares_y):
        for x in range(squares_x):
            if (x + y) % 2 == 0:
                x0, y0 = x * sq_w, y * sq_h
                img[y0:y0+sq_h, x0:x0+sq_w] = 255
    return img


def make_four_corners(height: int, width: int, size: int = 40) -> np.ndarray:
    """White squares in four corners - easy to find even with keystone."""
    img = np.zeros((height, width, 3), dtype=np.uint8)
    img[0:size, 0:size] = 255
    img[0:size, width-size:width] = 255
    img[height-size:height, 0:size] = 255
    img[height-size:height, width-size:width] = 255
    # center dot for orientation
    cv2.circle(img, (width//2, height//2), size//2, (255, 255, 255), -1)
    return img


def order_quad(pts: np.ndarray) -> np.ndarray:
    """Order 4 points TL, TR, BR, BL consistently."""
    # pts: (4,2)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    tl = pts[np.argmin(s)]
    br = pts[np.argmax(s)]
    tr = pts[np.argmin(d)]
    bl = pts[np.argmax(d)]
    return np.array([tl, tr, br, bl], dtype=np.float32)


def find_projector_bounds(
    frame_white: np.ndarray,
    frame_black: np.ndarray,
    cfg: CalibrationConfig
) -> Optional[np.ndarray]:
    """
    Given camera capture of white projected image and black,
    find quad of projector illumination in camera space.

    Returns: 4x2 float32 quad in camera pixel coords, ordered TL TR BR BL,
             or None if not found.
    """
    # diff white - black to isolate projector light (room 11x11 may have ambient)
    diff = cv2.absdiff(frame_white, frame_black)
    gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (cfg.blur_kernel, cfg.blur_kernel), 0)

    # Threshold - cheap projector is bright, but ambient may leak
    _, thresh = cv2.threshold(blur, cfg.pattern_white_threshold // 2, 255, cv2.THRESH_BINARY)

    # Morph to close holes
    kernel = np.ones((5, 5), np.uint8)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=2)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel, iterations=1)

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    # Largest by area should be projector
    largest = max(contours, key=cv2.contourArea)
    if cv2.contourArea(largest) < cfg.min_contour_area:
        return None

    # Approx to quad - allow for keystone skew
    eps = cv2.arcLength(largest, True) * 0.02
    approx = cv2.approxPolyDP(largest, eps, True)

    if len(approx) == 4:
        pts = approx.reshape(4, 2).astype(np.float32)
        return order_quad(pts)

    # fallback: minAreaRect box if not quad (very skewed)
    rect = cv2.minAreaRect(largest)
    box = cv2.boxPoints(rect).astype(np.float32)
    return order_quad(box)


def find_corners_precise(frame: np.ndarray) -> Optional[np.ndarray]:
    """
    When four-corner pattern is displayed, find inner corners of squares precisely.
    Returns 4 corners in camera space.
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    # Use Harris or goodFeatures
    # Lightweight: threshold white squares
    _, bw = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    # Filter small, expect 5 blobs (4 corners + center)
    centers = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < 200:
            continue
        M = cv2.moments(c)
        if M["m00"] == 0:
            continue
        cx = M["m10"] / M["m00"]
        cy = M["m01"] / M["m00"]
        centers.append((cx, cy, area))
    if len(centers) < 4:
        return None
    # take 4 largest excluding center? Center is small. Sort by area.
    centers = sorted(centers, key=lambda x: x[2], reverse=True)[:4]
    pts = np.array([[c[0], c[1]] for c in centers], dtype=np.float32)
    return order_quad(pts)
