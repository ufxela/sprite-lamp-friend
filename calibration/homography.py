"""
Homography math - isolated for reusability.
Pi 3 friendly: just numpy+cv2.

Two key transforms for this room:
    11x11 ft, projector opposite lamp wall, camera co-located.
    - H_proj_to_cam: projector pixel -> camera pixel
    - H_cam_to_proj: camera pixel -> projector pixel (inverse)
    - H_wall_to_proj: normalized wall 0-1 -> projector pixel (for pre-warp)
    - H_proj_to_wall: opposite

We compute once in calibrate(), then reuse everywhere.

Animation needs wall space: Sprite runs on ground/desk/chair?
Wall space is 0-1 UV of usable projection area. Warping makes animation
stay within bounds even with keystone.

Usage:
    H, W = homography.compute_homography(src_quad, dst_rect)
    pt_cam = homography.warp_point(pt_proj, H)
"""
import cv2
import numpy as np
from typing import Tuple, Optional


def compute_homography(
    src_pts: np.ndarray,
    dst_pts: np.ndarray,
    ransac_thresh: float = 5.0
) -> np.ndarray:
    """
    src_pts, dst_pts: (4,2) or (N,2) float32
    Returns 3x3 H s.t. dst = H * src
    """
    H, mask = cv2.findHomography(src_pts, dst_pts, cv2.RANSAC, ransac_thresh)
    if H is None:
        # fallback to direct 4-point
        H = cv2.getPerspectiveTransform(src_pts[:4].astype(np.float32), dst_pts[:4].astype(np.float32))
    return H


def warp_point(pt: Tuple[float, float], H: np.ndarray) -> Tuple[float, float]:
    x, y = pt
    p = np.array([x, y, 1.0], dtype=float)
    Hp = H @ p
    if abs(Hp[2]) < 1e-8:
        return (float('inf'), float('inf'))
    return (float(Hp[0] / Hp[2]), float(Hp[1] / Hp[2]))


def warp_image(image: np.ndarray, H: np.ndarray, out_size: Tuple[int, int]) -> np.ndarray:
    """
    out_size: (width, height)
    """
    return cv2.warpPerspective(image, H, out_size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))


def rect_from_quad(quad: np.ndarray, padding: float = 0.05) -> np.ndarray:
    """
    Given quad in TL TR BR BL order, compute largest axis-aligned rect inside
    that we can use as "wall" space. This fixes keystone by letterboxing slightly.

    Returns 4 points ordered same as quad, inset by padding.
    Cheap Amazon projectors often keystone vertically - this crops.
    """
    # Compute width/height from quad edges
    tl, tr, br, bl = quad
    # average edge lengths
    w1 = np.linalg.norm(tr - tl)
    w2 = np.linalg.norm(br - bl)
    h1 = np.linalg.norm(bl - tl)
    h2 = np.linalg.norm(br - tr)
    w = max(int((w1 + w2) / 2), 10)
    h = max(int((h1 + h2) / 2), 10)

    # Inset rect in quad's local space - simple: shrink toward centroid
    centroid = quad.mean(axis=0)
    inset_quad = centroid + (quad - centroid) * (1.0 - padding * 2)

    # But for wall space we want axis-aligned in projector? No, for now just return quad inset
    return inset_quad


def ideal_projector_rect(cfg, inset_quad: np.ndarray) -> np.ndarray:
    """
    What the animation system thinks is "full screen" - we map wall 0-1 UV to this rect.
    """
    w, h = cfg.projector_width, cfg.projector_height
    # inset by padding to avoid projector overscan on cheap Amazon units
    pad_x = int(w * cfg.wall_rect_padding)
    pad_y = int(h * cfg.wall_rect_padding)
    return np.array([
        [pad_x, pad_y],
        [w - pad_x, pad_y],
        [w - pad_x, h - pad_y],
        [pad_x, h - pad_y]
    ], dtype=np.float32)
